"""HER FACE FIRST design §8: the voice-turn-open record. Written by the ear bridge at 'heard' / reply done; read by the gate with the
Wall's on_air. Held through the thinking gap; free once the reply is done and off the air; fail open on a stale or missing file."""
from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lib"))
import face_first_gate as G  # noqa: E402
import face_first_signal as SIG  # noqa: E402


def test_publish_and_read_turn(tmp_path):
    f = str(tmp_path / "t")
    assert SIG.publish_turn(f, open=True, now=100.0)
    assert SIG.read_turn(f, now=105.0)["open"] is True
    assert SIG.read_turn(f, max_age_s=130.0, now=300.0) is None            # older than the cap: ignored
    SIG.publish_turn(f, open=False, now=100.0)
    assert SIG.read_turn(f, now=101.0) is None
    assert SIG.read_turn(str(tmp_path / "nope")) is None and SIG.read_turn("") is None


def test_turn_open_holds_the_thinking_gap():
    import time
    fn = G.state_with_turn(lambda: {"on_air": False, "in_pause": False}, "/x", 130.0)
    import face_first_signal
    face_first_signal.read_turn = lambda path, max_age_s=130.0, now=None: {"open": True, "reply_done": False}
    try:
        st = fn()
        assert st["on_air"] is True and st["in_pause"] is False
    finally:
        importlib.reload(face_first_signal)


def test_finished_reply_off_the_air_is_free(tmp_path):
    f = str(tmp_path / "t"); SIG.publish_turn(f, open=True, reply_done=True)
    free = G.state_with_turn(lambda: {"on_air": False, "in_pause": False}, f, 130.0)()
    assert not free.get("on_air")
    busy = G.state_with_turn(lambda: {"on_air": True, "in_pause": False}, f, 130.0)()
    assert busy["on_air"] is True


def test_pause_inside_a_reply_still_comes_from_the_valve(tmp_path):
    f = str(tmp_path / "t"); SIG.publish_turn(f, open=True)
    st = G.state_with_turn(lambda: {"on_air": True, "in_pause": True}, f, 130.0)()
    assert st["on_air"] and st["in_pause"]


def test_stale_or_missing_file_is_never_busy(tmp_path):
    st = G.state_with_turn(lambda: {"on_air": False, "in_pause": False}, str(tmp_path / "none"), 130.0)()
    assert not st.get("on_air")


def test_default_state_fn_reads_the_turn_file_beside_the_signal(monkeypatch, tmp_path):
    sig = tmp_path / "sig"
    monkeypatch.setenv("HOUSE_FACE_FIRST_SIGNAL", str(sig))
    monkeypatch.delenv("HOUSE_FACE_FIRST_TURN_FILE", raising=False)
    SIG.publish_turn(str(sig) + ".turn", open=True)
    SIG.publish(str(sig), on_air=False, in_pause=False)
    assert G.default_state_fn()()["on_air"] is True


def test_bridge_writes_the_record(monkeypatch, tmp_path):
    sys.path.insert(0, str(ROOT / "modules" / "ear"))
    from crissa_bridge import ear_bridge as eb
    sig = tmp_path / "sig"
    monkeypatch.setenv("HOUSE_FACE_FIRST_SIGNAL", str(sig))
    monkeypatch.delenv("HOUSE_FACE_FIRST_TURN_FILE", raising=False)
    eb._ff_turn(True)
    assert json.loads((tmp_path / "sig.turn").read_text())["open"] is True
    eb._reply_done(10)
    assert json.loads((tmp_path / "sig.turn").read_text())["reply_done"] is True
    monkeypatch.delenv("HOUSE_FACE_FIRST_SIGNAL")
    (tmp_path / "sig.turn").unlink()
    eb._ff_turn(True)
    assert not (tmp_path / "sig.turn").exists()                              # off: nothing written


def test_a_voiced_typed_ask_opens_the_turn_and_a_silent_one_does_not():
    src = (ROOT / "modules" / "ear" / "crissa_bridge" / "ear_bridge.py").read_text(encoding="utf-8")
    i = src.index("typed_turn.TURN.begin(_cancel_token, speak)")
    block = src[i:i + 400]
    assert "if speak:" in block and "_ff_turn(True)" in block
