"""The enrolled vectors stay in memory (b30, 12-22). Made-up vectors only."""
import json
import os

from crissa_presence import enroll_store as es


def _w(p, owner, n):
    p.write_text(json.dumps({"schema": "crissa-enroll/1", "owner": owner, "faces": [[float(n)] * 4]}))


def test_one_read_for_many_looks(tmp_path, monkeypatch):
    monkeypatch.delenv("CRISSA_PRESENCE_ENROLL_CACHE", raising=False)
    p = tmp_path / "enroll.json"
    _w(p, "a", 1)
    before = es.DISK_READS
    for _ in range(25):
        assert es.read_enroll_cached(p)["owner"] == "a"
    assert es.DISK_READS - before == 1


def test_changed_file_reloads(tmp_path, monkeypatch):
    monkeypatch.delenv("CRISSA_PRESENCE_ENROLL_CACHE", raising=False)
    p = tmp_path / "enroll.json"
    _w(p, "a", 1)
    es.read_enroll_cached(p)
    _w(p, "bb", 2)
    st = p.stat()
    os.utime(p, ns=(st.st_atime_ns, st.st_mtime_ns + 5_000_000_000))
    assert es.read_enroll_cached(p)["owner"] == "bb"


def test_switch_zero_reads_every_look(tmp_path, monkeypatch):
    monkeypatch.setenv("CRISSA_PRESENCE_ENROLL_CACHE", "0")
    p = tmp_path / "enroll.json"
    _w(p, "a", 1)
    before = es.DISK_READS
    for _ in range(5):
        es.read_enroll_cached(p)
    assert es.DISK_READS - before == 5


def test_missing_file_is_empty_and_not_remembered(tmp_path, monkeypatch):
    monkeypatch.delenv("CRISSA_PRESENCE_ENROLL_CACHE", raising=False)
    p = tmp_path / "enroll.json"
    assert es.read_enroll_cached(p) == {}
    _w(p, "a", 1)
    assert es.read_enroll_cached(p)["owner"] == "a"
