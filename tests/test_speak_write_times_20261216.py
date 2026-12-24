"""b30 HOUSE_SPEAK_WRITE_TIMES (default on; 12-16 the 7.1 s silence in r52610-2-p4: her player ran dry mid-line with the
voice already made). Every write into her player is timed, and the air clock keeps per line a summary + the notable writes
(a write that blocked, a long wait before one, little voice queued ahead of the ear) so the next real reading names the step
that went still. 0 = no record. No audio, no posts: the record is driven directly."""
import importlib.util
import json
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _hs(monkeypatch, tmp_path, **env):
    monkeypatch.setenv("HOUSE_SPEAK_LINE_LOG_PATH", str(tmp_path / "lines.jsonl"))
    monkeypatch.setenv("VO_MOUTH_URL", "http://127.0.0.1:9/v1/mouth")
    monkeypatch.setenv("HOUSE_TTS_GATE", str(tmp_path / "gate.json"))
    monkeypatch.setenv("HOUSE_VOICE_CACHE_URL", "")
    monkeypatch.setenv("HOUSE_HEAR_HEALTH_URL", "")
    for k, v in env.items():
        monkeypatch.setenv(k, v)
    spec = importlib.util.spec_from_file_location("hs_write_times", ROOT / "scripts" / "house-speak.py")
    hs = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(hs)
    return hs


class _SlowFile:
    def __init__(self, block_s=0.0):
        self.block_s, self.got = block_s, []

    def write(self, b):
        time.sleep(self.block_s)
        self.got.append(bytes(b))
        return len(b)

    def flush(self):
        pass


def test_a_write_into_her_player_is_timed(monkeypatch, tmp_path):
    hs = _hs(monkeypatch, tmp_path)
    p = hs._FlushedPipe(_SlowFile(block_s=0.06))
    assert p.write(b"\0" * 4800) == 4800
    assert hs._LAST_WRITE[2] == 4800 and 0.05 <= hs._LAST_WRITE[1] < 1.0


def test_a_dry_spell_and_a_blocked_write_are_named(monkeypatch, tmp_path):
    hs = _hs(monkeypatch, tmp_path)
    air = hs.MouthAir(time.time(), 24000)
    one_s = 24000 * 2
    air.samples = 24000 * 3                           # 3 s of voice written ...
    air.air_at = time.time() - 2.0                    # ... 2 s ago: about 1 s queued ahead of the ear
    hs._LAST_WRITE[:] = [time.time(), 0.002, one_s]
    air._write_time(b"\0" * one_s)
    air._wt_last -= 7.0                               # the next write comes 7 s later
    air.air_at -= 7.0                                 # (the same 7 s on the air clock): the queue ran dry
    hs._LAST_WRITE[:] = [time.time(), 0.300, one_s]   # and the write itself blocked 0.3 s
    air._write_time(b"\0" * one_s)
    w = hs._LINE["write_times"]
    assert w["n"] == 2 and w["bytes"] == 2 * one_s
    assert w["max_block_ms"] == 300.0
    assert 6.5 <= w["max_wait_s"] <= 7.5
    assert w["min_ahead_s"] < -5.0                    # dry: negative = the ear waited for her voice
    at, block_ms, wait_s, nbytes, ahead_s = w["notable"][-1]
    assert block_ms == 300.0 and wait_s > 6.5 and nbytes == one_s and ahead_s < -5.0
    rec = json.loads(json.dumps({k: v for k, v in hs._LINE.items() if not k.startswith("_")}))
    assert "write_times" in rec and not any(k.startswith("_") for k in rec["write_times"])


def test_an_ordinary_line_keeps_a_small_record(monkeypatch, tmp_path):
    hs = _hs(monkeypatch, tmp_path)
    air = hs.MouthAir(time.time() + 30.0, 24000)     # far ahead: never low
    air.samples = 24000 * 40
    for _ in range(500):
        hs._LAST_WRITE[:] = [time.time(), 0.001, 4800]
        air._write_time(b"\0" * 4800)
    w = hs._LINE["write_times"]
    assert w["n"] == 500 and w["notable"] == []
    assert len(w["every_10th"]) == 50 and len(json.dumps(w)) < 4000


def test_off_keeps_no_record(monkeypatch, tmp_path):
    hs = _hs(monkeypatch, tmp_path, HOUSE_SPEAK_WRITE_TIMES="0")
    air = hs.MouthAir(time.time(), 24000)
    air._write_time(b"\0" * 4800)
    assert "write_times" not in hs._LINE


def test_feed_records_before_anything_else(monkeypatch, tmp_path):
    hs = _hs(monkeypatch, tmp_path)
    src = (ROOT / "scripts" / "house-speak.py").read_text()
    body = src.split("    def feed(self, pcm: bytes) -> None:", 1)[1]
    assert body.split("try:", 1)[0].strip().endswith("self._write_time(pcm)")
