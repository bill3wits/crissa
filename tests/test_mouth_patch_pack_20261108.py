"""Engine at 48 step 3: the packed disk form - header + one shared lossless blob per distinct picture (1c 2026-11-08)."""
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "lib"))
import mouth_patch_disk as D  # noqa: E402


def _tier(tmp_path, monkeypatch, pack="1"):
    monkeypatch.setenv("HOUSE_MOUTH_PATCH_DISK_DIR", str(tmp_path))
    monkeypatch.setenv("HOUSE_MOUTH_PATCH_DISK_GB", "1")
    monkeypatch.setenv("HOUSE_MOUTH_PATCH_PACK", pack)
    return D.DiskTier("abc", log=lambda m: None)


def _ent(seed=0, shape=(60, 90, 3), side=None):
    rng = np.random.default_rng(seed)
    roi = np.clip(rng.normal(120, 30, shape), 0, 255).astype(np.uint8)
    return ((10, 10 + shape[0], 20, 20 + shape[1]), bytes(range(16)), roi, side or {"cell": "x", "n": 3})


def test_a_packed_entry_comes_back_bit_exact(tmp_path, monkeypatch):
    t = _tier(tmp_path, monkeypatch)
    e = _ent(1)
    assert t.put(b"k1" * 8, e)
    got = t.get(b"k1" * 8)
    assert got[0] == e[0] and got[1] == e[1] and got[3] == e[3]
    assert got[2].tobytes() == e[2].tobytes() and got[2].shape == e[2].shape


def test_two_keys_with_the_same_picture_share_one_blob(tmp_path, monkeypatch):
    t = _tier(tmp_path, monkeypatch)
    e = _ent(2)
    assert t.put(b"a" * 16, e) and t.put(b"b" * 16, (e[0], e[1], e[2], {"cell": "other class"}))
    blobs = list((t.dir / "blob").rglob("*.bin"))
    assert len(blobs) == 1 and t.stats["blobs"] == 1 and t.stats["blob_shared"] == 1
    assert t.get(b"b" * 16)[3] == {"cell": "other class"} and t.get(b"a" * 16)[2].tobytes() == e[2].tobytes()


def test_the_packed_form_is_smaller_than_raw(tmp_path, monkeypatch):
    smooth = np.zeros((200, 300, 3), np.uint8); smooth[:] = (200, 150, 120); smooth[50:150, 60:240] = (180, 90, 80)
    e = (( 0, 200, 0, 300), bytes(16), smooth, {})
    packed = _tier(tmp_path / "p", monkeypatch); packed.put(b"k" * 16, e)
    raw = _tier(tmp_path / "r", monkeypatch, pack="0"); raw.put(b"k" * 16, e)
    assert packed.used < raw.used * 0.5 and raw.get(b"k" * 16)[2].tobytes() == smooth.tobytes()


def test_a_shape_webp_cannot_hold_is_stored_raw_and_still_exact(tmp_path, monkeypatch):
    t = _tier(tmp_path, monkeypatch)
    gray = (( 0, 5, 0, 7), bytes(16), np.arange(35, dtype=np.uint8).reshape(5, 7), {})
    assert t.put(b"g" * 16, gray)
    assert t.get(b"g" * 16)[2].tobytes() == gray[2].tobytes()


def test_a_corrupt_blob_is_a_miss_and_the_kill_writes_the_old_form(tmp_path, monkeypatch):
    t = _tier(tmp_path, monkeypatch)
    e = _ent(3); t.put(b"c" * 16, e)
    bp = next((t.dir / "blob").rglob("*.bin")); bp.write_bytes(bp.read_bytes()[:-5] + b"xxxxx")
    assert t.get(b"c" * 16) is None and t.stats["bad"] == 1
    t2 = _tier(tmp_path / "old", monkeypatch, pack="0"); t2.put(b"d" * 16, e)
    assert t2.path(b"d" * 16).read_bytes()[:4] == D.MAGIC and not (t2.dir / "blob").exists()
    t3 = _tier(tmp_path / "old", monkeypatch, pack="1")
    assert t3.get(b"d" * 16)[2].tobytes() == e[2].tobytes()          # v1 files are still read with the pack on
