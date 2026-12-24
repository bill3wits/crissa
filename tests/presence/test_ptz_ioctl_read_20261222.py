"""b30 12-22: get_ctrl reads by ioctl in process (RAIL_CAMERA_CTRL_READ), v4l2-ctl as the fallback; face model threads."""
from __future__ import annotations

import fcntl
import os
import struct
import subprocess
import sys
import types

import pytest

from crissa_presence import ptz, ports


@pytest.fixture(autouse=True)
def _clean(monkeypatch):
    monkeypatch.delenv("RAIL_CAMERA_CTRL_READ", raising=False)
    monkeypatch.setattr(ports, "camera_off", lambda: False)
    ptz._FDS.clear()
    monkeypatch.setattr(ptz.os, "open", lambda *a, **k: 77)
    monkeypatch.setattr(ptz.os, "close", lambda fd: None)
    yield
    ptz._FDS.clear()


def _no_cli(monkeypatch):
    def boom(*a, **k):
        raise AssertionError("v4l2-ctl was started")
    monkeypatch.setattr(subprocess, "run", boom)


def _fake_cli(monkeypatch, value):
    calls = []

    def run(cmd, **k):
        calls.append(cmd)
        return subprocess.CompletedProcess(cmd, 0, "pan_absolute: %d\n" % value, "")
    monkeypatch.setattr(subprocess, "run", run)
    return calls


def test_ioctl_value_no_subprocess(monkeypatch):
    _no_cli(monkeypatch)
    seen = []

    def fake(fd, req, buf, mut=True):
        cid, _ = struct.unpack("Ii", bytes(buf))
        seen.append((fd, req, cid))
        buf[:] = struct.pack("Ii", cid, -7200)
        return 0
    monkeypatch.setattr(fcntl, "ioctl", fake)
    assert ptz.get_ctrl("/dev/video0", "pan_absolute") == -7200
    assert ptz.get_ctrl("/dev/video0", "tilt_absolute") == -7200
    assert seen[0][1] == 0xC008561B and seen[0][2] == 0x009A0908 and seen[1][2] == 0x009A0909
    assert list(ptz._FDS) == ["/dev/video0"]         # one fd kept


def test_ioctl_error_falls_back_once(monkeypatch):
    calls = _fake_cli(monkeypatch, 3600)

    def bad(*a, **k):
        raise OSError(25, "no")
    monkeypatch.setattr(fcntl, "ioctl", bad)
    assert ptz.get_ctrl("/dev/video0", "pan_absolute") == 3600
    assert len(calls) == 1
    assert ptz._FDS == {}                            # a failed fd is dropped (re-opened next time)


def test_unknown_name_uses_cli(monkeypatch):
    calls = _fake_cli(monkeypatch, 5)
    monkeypatch.setattr(fcntl, "ioctl", lambda *a, **k: pytest.fail("ioctl asked"))
    assert ptz.get_ctrl("/dev/video0", "brightness") == 5
    assert len(calls) == 1


def test_cli_switch_only_cli(monkeypatch):
    monkeypatch.setenv("RAIL_CAMERA_CTRL_READ", "cli")
    calls = _fake_cli(monkeypatch, 900)
    monkeypatch.setattr(fcntl, "ioctl", lambda *a, **k: pytest.fail("ioctl asked"))
    assert ptz.get_ctrl("/dev/video0", "pan_absolute") == 900
    assert calls == [["v4l2-ctl", "-d", "/dev/video0", "--get-ctrl=pan_absolute"]]


def test_camera_off_neither(monkeypatch):
    monkeypatch.setattr(ports, "camera_off", lambda: True)
    monkeypatch.setattr(ports, "say_once", lambda *a, **k: None)
    _no_cli(monkeypatch)
    monkeypatch.setattr(fcntl, "ioctl", lambda *a, **k: pytest.fail("ioctl asked"))
    monkeypatch.setattr(ptz.os, "open", lambda *a, **k: pytest.fail("device opened"))
    assert ptz.get_ctrl("/dev/video0", "pan_absolute") is None


def test_no_caching(monkeypatch):
    _no_cli(monkeypatch)
    vals = iter([10, 20])

    def fake(fd, req, buf, mut=True):
        buf[:] = struct.pack("Ii", 0x009A0908, next(vals))
    monkeypatch.setattr(fcntl, "ioctl", fake)
    assert ptz.get_ctrl("d", "pan_absolute") == 10
    assert ptz.get_ctrl("d", "pan_absolute") == 20


def test_open_failure_falls_back(monkeypatch):
    def noopen(*a, **k):
        raise FileNotFoundError("x")
    monkeypatch.setattr(ptz.os, "open", noopen)
    calls = _fake_cli(monkeypatch, 1)
    assert ptz.get_ctrl("/dev/nope", "pan_absolute") == 1 and len(calls) == 1


# ---- the face model's options
def _fake_ort(monkeypatch):
    class SO:
        def __init__(self):
            self.entries = {}

        def add_session_config_entry(self, k, v):
            self.entries[k] = v
    made = {}

    def sess(path, sess_options=None, providers=None):
        made["so"] = sess_options
        return object()
    mod = types.SimpleNamespace(SessionOptions=SO, InferenceSession=sess)
    monkeypatch.setitem(sys.modules, "onnxruntime", mod)
    return made


def _engine(monkeypatch, tmp_path, threads=None):
    from crissa_presence import face_engine as fe
    f = tmp_path / "m.onnx"
    f.write_text("x")
    monkeypatch.setattr(fe, "AURAFACE", f)
    monkeypatch.setattr(fe, "LANDMARKER", f)
    monkeypatch.setattr(fe, "import_mediapipe", lambda: types.SimpleNamespace(
        tasks=types.SimpleNamespace(
            BaseOptions=lambda **k: None,
            vision=types.SimpleNamespace(FaceLandmarkerOptions=lambda **k: None,
                                         FaceLandmarker=types.SimpleNamespace(create_from_options=lambda o: object())))))
    return fe.FaceEngine(threads=threads)


def test_threads_default_two():
    import importlib
    from crissa_presence import face_engine as fe
    old = os.environ.pop("RAIL_FACE_ORT_THREADS", None)
    try:
        assert importlib.reload(fe)._DEFAULT_THREADS == 2
        os.environ["RAIL_FACE_ORT_THREADS"] = "5"
        assert importlib.reload(fe)._DEFAULT_THREADS == 5
    finally:
        os.environ.pop("RAIL_FACE_ORT_THREADS", None)
        if old is not None:
            os.environ["RAIL_FACE_ORT_THREADS"] = old
        importlib.reload(fe)


def test_spin_entry_by_switch(monkeypatch, tmp_path):
    made = _fake_ort(monkeypatch)
    monkeypatch.delenv("RAIL_FACE_ORT_SPIN", raising=False)
    _engine(monkeypatch, tmp_path, threads=2)
    so = made["so"]
    assert so.intra_op_num_threads == 2 and so.inter_op_num_threads == 1
    assert so.entries == {"session.intra_op.allow_spinning": "0"}
    monkeypatch.setenv("RAIL_FACE_ORT_SPIN", "1")
    _engine(monkeypatch, tmp_path, threads=2)
    assert made["so"].entries == {}
