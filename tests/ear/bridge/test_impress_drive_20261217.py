"""b30 G3: Layer A LibreOffice Impress UNO drive, confined outputs/, fast voice stop, and X11 human-takeover pause."""
from __future__ import annotations

import ctypes
import json
import os
import shutil
import signal
import socket
import subprocess
import sys
import time
import zipfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "lib"))
sys.path.insert(0, str(ROOT / "modules" / "ear"))
sys.path.insert(0, str(ROOT / "modules" / "tools"))

import tool_gate  # noqa: E402
import crissa_deck_export as DE  # noqa: E402
from crissa_bridge import display_call, impress_call, impress_drive  # noqa: E402


class _FakeUnoBackend:
    """In-process deterministic Layer A UNO backend matching impress_uno_worker.py JSON contract."""

    def __init__(self, port: int, deck_path: Path) -> None:
        self.port = port
        self.deck_path = Path(deck_path)
        self.active_slide = 1
        self.slides = [
            [{"index": 0, "name": "title_1", "kind": "TextShape", "x_cm": 1.5, "y_cm": 1.0, "w_cm": 20.0, "h_cm": 2.0, "text": "Overview"}],
            [{"index": 0, "name": "node_1", "kind": "RectangleShape", "x_cm": 2.0, "y_cm": 4.0, "w_cm": 6.0, "h_cm": 2.5, "text": "Step 1"}],
        ]
        self.saved_paths: list[str] = []
        self.closed = False

    def _state(self) -> dict:
        return {
            "slide_count": len(self.slides),
            "active_slide": self.active_slide,
            "slide_name": f"slide{self.active_slide}",
            "url": f"file://{self.deck_path}",
            "modified": True,
            "shapes": [dict(s) for s in self.slides[self.active_slide - 1]],
        }

    def _find(self, name: str, idx):
        cur = self.slides[self.active_slide - 1]
        if name:
            for i, s in enumerate(cur):
                if s["name"].lower() == name.lower():
                    return i, s
        if isinstance(idx, int) and 0 <= idx < len(cur):
            return idx, cur[idx]
        raise ValueError("shape not found")

    def call(self, req: dict, timeout_s: float = 15.0) -> dict:
        op = req.get("op")
        try:
            if op == "state":
                return {"ok": True, "state": self._state()}
            if op == "select_slide":
                s = int(req["slide"])
                if not (1 <= s <= len(self.slides)):
                    return {"ok": False, "error": f"slide {s} out of range"}
                self.active_slide = s
                return {"ok": True, "state": self._state()}
            if op == "add_shape":
                if req.get("slide") is not None:
                    self.active_slide = int(req["slide"])
                cur = self.slides[self.active_slide - 1]
                sh = {
                    "index": len(cur),
                    "name": req.get("name") or f"shape_{len(cur) + 1}",
                    "kind": req.get("kind") or "rect",
                    "x_cm": float(req.get("x_cm", 2.0)),
                    "y_cm": float(req.get("y_cm", 3.0)),
                    "w_cm": float(req.get("w_cm", 6.5)),
                    "h_cm": float(req.get("h_cm", 2.8)),
                    "text": str(req.get("text") or ""),
                }
                cur.append(sh)
                return {"ok": True, "added": dict(sh), "state": self._state()}
            if op == "move_shape":
                _i, sh = self._find(str(req.get("name") or ""), req.get("shape_index"))
                if req.get("x_cm") is not None:
                    sh["x_cm"] = float(req["x_cm"])
                if req.get("y_cm") is not None:
                    sh["y_cm"] = float(req["y_cm"])
                if req.get("w_cm") is not None:
                    sh["w_cm"] = float(req["w_cm"])
                if req.get("h_cm") is not None:
                    sh["h_cm"] = float(req["h_cm"])
                return {"ok": True, "moved": dict(sh), "state": self._state()}
            if op == "edit_text":
                _i, sh = self._find(str(req.get("name") or ""), req.get("shape_index"))
                sh["text"] = str(req.get("text") or "")
                return {"ok": True, "edited": dict(sh), "state": self._state()}
            if op == "save":
                p = str(req.get("path") or self.deck_path)
                self.saved_paths.append(p)
                return {"ok": True, "saved": p, "state": self._state()}
            return {"ok": False, "error": f"unknown op {op}"}
        except Exception as exc:  # noqa: BLE001
            return {"ok": False, "error": str(exc)}

    def close(self) -> None:
        self.closed = True


def _pick_free_display() -> str:
    for n in range(91, 130):
        if not Path(f"/tmp/.X11-unix/X{n}").exists() and not Path(f"/tmp/.X{n}-lock").exists():
            return f":{n}"
    return ":99"


def _make_sample_deck(home: Path, name: str = "q4-review.odp") -> Path:
    out_dir = home / "outputs"
    res = DE.export_odp(
        {
            "mode": "slide",
            "title": "Q4 Review",
            "slides": [
                {"title": "Overview", "objects": [{"id": "c1", "kind": "card", "title": "Revenue", "body": "$1.84M", "x": 80, "y": 180}]},
                {"title": "Next Steps", "objects": [{"id": "n1", "kind": "node", "title": "Approve", "x": 120, "y": 240}]},
            ],
        },
        out_dir=out_dir,
        filename=name,
    )
    return Path(res["path"])


def test_dark_switch_guest_refused_and_office_allowed(monkeypatch):
    monkeypatch.delenv("CRISSA_DESKTOP_CONTROL", raising=False)
    assert impress_call.on() is False
    assert impress_call.tools() == []
    assert impress_call.handles("impress_drive") is False

    # Manifest complies with Choice B (Office allowed, writes confined, zero outcalls)
    manifest = json.loads((ROOT / "modules" / "tools" / "impress_drive" / "tool.json").read_text(encoding="utf-8"))
    assert manifest["switch"] == {"env": "CRISSA_DESKTOP_CONTROL", "default": "off"}
    assert manifest["permissions"]["office"] == "allowed"
    assert manifest["permissions"]["writes_confined"] is True
    assert manifest["permissions"]["calls_out"] is False
    assert tool_gate.derive_office(manifest["permissions"]) == "allowed"

    # Enabled: offered via display_call.tools(), guest refused
    monkeypatch.setenv("CRISSA_DESKTOP_CONTROL", "1")
    assert impress_call.on() is True
    assert impress_call.handles("impress_drive") is True
    assert any(t["function"]["name"] == "impress_drive" for t in display_call.tools())

    impress_call.note_asker("guest", False)
    assert "only for the person who is identified" in impress_call.run("impress_drive", {"action": "state"})


def test_outputs_path_confinement_rejects_escape(tmp_path):
    p = impress_drive.safe_deck_path("pitch-deck", home=tmp_path)
    assert p == (tmp_path / "outputs" / "pitch-deck.odp").resolve()

    p2 = impress_drive.safe_deck_path(str(p), home=tmp_path)
    assert p2 == p

    for bad in ("", "../secret.odp", "../../etc/passwd", "sub/deck.odp", "/tmp/outside.odp"):
        with pytest.raises(ValueError):
            impress_drive.safe_deck_path(bad, home=tmp_path)


def test_layer_a_actions_backup_and_state_roundtrip(tmp_path, monkeypatch):
    monkeypatch.setenv("CRISSA_DESKTOP_CONTROL", "1")
    deck = _make_sample_deck(tmp_path, "q4-review.odp")
    backends: list[_FakeUnoBackend] = []

    def _factory(port, path):
        b = _FakeUnoBackend(port, path)
        backends.append(b)
        return b

    sess = impress_drive.ImpressSession(home=tmp_path, backend_factory=_factory, monitor_input=False)
    impress_call.set_session(sess)
    impress_call.note_asker("allow", True)
    try:
        r_open = impress_call.run("impress_drive", {"action": "open", "filename": deck.name}, home=tmp_path)
        assert "impress ok: q4-review.odp" in r_open and "slide 1/2" in r_open
        assert (tmp_path / "outputs" / "q4-review.bak.odp").is_file()

        r_sel = impress_call.run("impress_drive", {"action": "select_slide", "slide": 2}, home=tmp_path)
        assert "slide 2/2" in r_sel and "node_1" in r_sel

        r_add = impress_call.run("impress_drive", {
            "action": "add_shape", "kind": "round_rect", "name": "kpi_box",
            "x_cm": 12.0, "y_cm": 4.0, "w_cm": 8.0, "h_cm": 3.0, "text": "Cap Rate 6.46%",
        }, home=tmp_path)
        assert "kpi_box" in r_add and "Cap Rate 6.46%" in r_add

        r_mv = impress_call.run("impress_drive", {"action": "move_shape", "name": "kpi_box", "x_cm": 14.5, "y_cm": 5.5}, home=tmp_path)
        assert "@(14.5,5.5 cm" in r_mv

        r_ed = impress_call.run("impress_drive", {"action": "edit_text", "name": "kpi_box", "text": "Cap Rate 6.50%"}, home=tmp_path)
        assert "Cap Rate 6.50%" in r_ed

        r_sv = impress_call.run("impress_drive", {"action": "save", "filename": "q4-review-v2.odp"}, home=tmp_path)
        assert "saved: q4-review-v2.odp" in r_sv
        assert backends[0].saved_paths[-1] == str((tmp_path / "outputs" / "q4-review-v2.odp").resolve())

        # Save outside outputs/ is rejected
        r_esc = impress_call.run("impress_drive", {"action": "save", "filename": "../outside.odp"}, home=tmp_path)
        assert r_esc.startswith("NOT DONE:")

        r_cl = impress_call.run("impress_drive", {"action": "close"}, home=tmp_path)
        assert "closed:" in r_cl and backends[0].closed is True
    finally:
        impress_call.set_session(None)


def test_voice_fast_stop_hands_off_pauses_immediately(tmp_path, monkeypatch):
    monkeypatch.setenv("CRISSA_DESKTOP_CONTROL", "1")
    for phrase in ("Stop", "Stop.", "Hands off", "Crissa, hands off!", "Let go", "Cancel", "Pause Impress"):
        assert impress_call.stop_heard(phrase) is True, phrase
    for non_stop in ("Don't stop", "Do not cancel that", "Please move the title box two centimeters to the right and bold it now"):
        assert impress_call.stop_heard(non_stop) is False, non_stop

    deck = _make_sample_deck(tmp_path, "stop-test.odp")
    sess = impress_drive.ImpressSession(home=tmp_path, backend_factory=_FakeUnoBackend, monitor_input=False)
    impress_call.set_session(sess)
    impress_call.note_asker("allow", True)
    try:
        impress_call.run("impress_drive", {"action": "open", "filename": deck.name}, home=tmp_path)
        assert impress_call.active() is True

        paused, spoken = impress_call.pause_from_voice("Hands off")
        assert paused is True and spoken == impress_call.STOP_LINE
        assert sess.paused is True and "Hands off" in sess.pause_reason

        # Mutating calls are immediately blocked while paused
        blocked = impress_call.run("impress_drive", {"action": "edit_text", "name": "title_1", "text": "No"}, home=tmp_path)
        assert blocked.startswith("PAUSED:")

        # Read-only state still works and reports PAUSED
        st_txt = impress_call.run("impress_drive", {"action": "state"}, home=tmp_path)
        assert "PAUSED" in st_txt

        # Prompt note warns Crissa she is paused
        assert "PAUSED" in impress_call.note()

        # Resume restores editing
        assert "resumed:" in impress_call.run("impress_drive", {"action": "resume"}, home=tmp_path)
        ok_edit = impress_call.run("impress_drive", {"action": "edit_text", "name": "title_1", "text": "Updated"}, home=tmp_path)
        assert "Updated" in ok_edit
    finally:
        sess.close()
        impress_call.set_session(None)


def test_real_x11_human_mouse_takeover_on_scratch_xvfb(tmp_path, monkeypatch):
    """Real X11 HumanInputMonitor on a scratch Xvfb display (never touches the User's screen)."""
    if not shutil.which("Xvfb"):
        pytest.skip("Xvfb not installed")
    monkeypatch.setenv("CRISSA_DESKTOP_CONTROL", "1")
    disp = _pick_free_display()
    xvfb = subprocess.Popen(["Xvfb", disp, "-screen", "0", "1280x720x24"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    deck = _make_sample_deck(tmp_path, "mouse-yield.odp")
    sess = None
    try:
        time.sleep(0.4)
        sess = impress_drive.ImpressSession(home=tmp_path, backend_factory=_FakeUnoBackend, display=disp, monitor_input=True)
        impress_call.set_session(sess)
        impress_call.note_asker("allow", True)
        res = sess.open(deck.name)
        assert res["ok"] is True and sess.paused is False

        # Wait briefly for monitor baseline sample, then warp real X11 cursor on scratch Xvfb
        time.sleep(0.15)
        x11 = ctypes.CDLL("libX11.so.6")
        x11.XOpenDisplay.restype = ctypes.c_void_p
        x11.XOpenDisplay.argtypes = [ctypes.c_char_p]
        x11.XDefaultRootWindow.restype = ctypes.c_ulong
        x11.XDefaultRootWindow.argtypes = [ctypes.c_void_p]
        x11.XWarpPointer.argtypes = [ctypes.c_void_p, ctypes.c_ulong, ctypes.c_ulong,
                                     ctypes.c_int, ctypes.c_int, ctypes.c_uint, ctypes.c_uint, ctypes.c_int, ctypes.c_int]
        x11.XFlush.argtypes = [ctypes.c_void_p]
        x11.XCloseDisplay.argtypes = [ctypes.c_void_p]

        dpy = x11.XOpenDisplay(disp.encode("utf-8"))
        assert dpy, f"could not open scratch Xvfb {disp}"
        try:
            root = x11.XDefaultRootWindow(dpy)
            x11.XWarpPointer(dpy, 0, root, 0, 0, 0, 0, 320, 240)
            x11.XFlush(dpy)
        finally:
            x11.XCloseDisplay(dpy)

        # Monitor must auto-pause within 0.8s
        deadline = time.monotonic() + 0.8
        while not sess.paused and time.monotonic() < deadline:
            time.sleep(0.03)
        assert sess.paused is True, "HumanInputMonitor did not pause on real X11 pointer move"
        assert "mouse moved" in sess.pause_reason

        # Editing is refused until explicit resume
        blocked = sess.move_shape(name="title_1", x_cm=5.0, y_cm=2.0)
        assert blocked["ok"] is False and blocked.get("paused") is True

        # Resume resets baseline and allows editing again
        assert sess.resume()["ok"] is True
        time.sleep(0.12)
        assert sess.paused is False
        assert sess.move_shape(name="title_1", x_cm=5.0, y_cm=2.0)["ok"] is True
    finally:
        if sess is not None:
            sess.close()
        impress_call.set_session(None)
        xvfb.terminate()
        try:
            xvfb.wait(timeout=3)
        except subprocess.TimeoutExpired:
            xvfb.kill()


def test_live_loimpress_visible_window_and_loopback_uno_on_scratch_xvfb(tmp_path, monkeypatch):
    """Live Impress on a scratch Xvfb display: proves visible X11 window + loopback UNO socket (+ full UNO RPC if python3-uno is installed)."""
    if not shutil.which("Xvfb") or not impress_drive.find_impress_binary():
        pytest.skip("Xvfb or libreoffice-impress not installed")
    monkeypatch.setenv("CRISSA_DESKTOP_CONTROL", "1")
    disp = _pick_free_display()
    deck = _make_sample_deck(tmp_path, "live-impress.odp")
    xvfb = subprocess.Popen(["Xvfb", disp, "-screen", "0", "1280x720x24"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    has_pyuno = subprocess.run([impress_drive.uno_python_bin(), "-c", "import uno"], capture_output=True).returncode == 0

    try:
        time.sleep(0.4)
        if has_pyuno:
            # Full live end-to-end Layer A UNO round-trip against visible Impress on Xvfb!
            sess = impress_drive.ImpressSession(
                home=tmp_path, display=disp, monitor_input=False, user_profile=tmp_path / "lo_prof",
            )
            try:
                r_open = sess.open(deck.name, timeout_s=20.0)
                assert r_open["ok"] is True, r_open
                assert r_open["state"]["slide_count"] == 2
                assert sess.select_slide(2)["state"]["active_slide"] == 2
                r_add = sess.add_shape(kind="rect", name="live_box", x_cm=3.0, y_cm=6.0, w_cm=9.0, h_cm=3.0, text="Live UNO")
                assert r_add["ok"] is True
                assert sess.move_shape(name="live_box", x_cm=5.0, y_cm=7.0)["ok"] is True
                assert sess.edit_text(name="live_box", text="Saved By Crissa")["ok"] is True
                assert sess.save("live-impress-saved.odp")["ok"] is True
                saved = tmp_path / "outputs" / "live-impress-saved.odp"
                assert saved.is_file()
                with zipfile.ZipFile(saved, "r") as zf:
                    assert "Saved By Crissa" in zf.read("content.xml").decode("utf-8")
            finally:
                sess.close()
        else:
            # Verify live loimpress opens deck in a visible X11 window on scratch Xvfb and binds loopback UNO port,
            # AND ImpressSession reports the exact missing python3-uno dependency cleanly.
            port = impress_drive.pick_free_port()
            env = dict(os.environ, DISPLAY=disp, GDK_BACKEND="x11")
            env.pop("WAYLAND_DISPLAY", None)
            env.pop("XDG_SESSION_TYPE", None)
            lo = subprocess.Popen(
                impress_drive.find_impress_binary() + [
                    "--norestore", "--nologo", "--nofirststartwizard",
                    f"-env:UserInstallation=file://{(tmp_path / 'lo_prof_raw').resolve()}",
                    f"--accept=socket,host=127.0.0.1,port={port};urp;StarOffice.ComponentContext",
                    str(deck),
                ],
                env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True,
            )
            try:
                assert impress_drive.wait_for_tcp(port, timeout_s=15.0) is True
                # Verify an X11 window is mapped on the scratch Xvfb display
                x11 = ctypes.CDLL("libX11.so.6")
                x11.XOpenDisplay.restype = ctypes.c_void_p
                x11.XOpenDisplay.argtypes = [ctypes.c_char_p]
                x11.XDefaultRootWindow.restype = ctypes.c_ulong
                x11.XDefaultRootWindow.argtypes = [ctypes.c_void_p]
                x11.XQueryTree.argtypes = [
                    ctypes.c_void_p, ctypes.c_ulong, ctypes.POINTER(ctypes.c_ulong), ctypes.POINTER(ctypes.c_ulong),
                    ctypes.POINTER(ctypes.POINTER(ctypes.c_ulong)), ctypes.POINTER(ctypes.c_uint),
                ]
                x11.XFree.argtypes = [ctypes.c_void_p]
                x11.XCloseDisplay.argtypes = [ctypes.c_void_p]
                dpy = x11.XOpenDisplay(disp.encode("utf-8"))
                assert dpy
                try:
                    root = x11.XDefaultRootWindow(dpy)
                    nkids = ctypes.c_uint(0)
                    for _ in range(25):
                        r_ret, p_ret = ctypes.c_ulong(), ctypes.c_ulong()
                        kids = ctypes.POINTER(ctypes.c_ulong)()
                        x11.XQueryTree(dpy, root, ctypes.byref(r_ret), ctypes.byref(p_ret), ctypes.byref(kids), ctypes.byref(nkids))
                        if kids:
                            x11.XFree(kids)
                        if nkids.value > 0:
                            break
                        time.sleep(0.2)
                    assert nkids.value > 0, "loimpress did not map a visible window on scratch Xvfb"
                finally:
                    x11.XCloseDisplay(dpy)
            finally:
                impress_drive._PG.end_group(impress_drive._PG.own_group(lo), lo, term_wait_s=3.0)
                try:
                    lo.wait(timeout=1)
                except Exception:  # noqa: BLE001
                    pass

            # Confirm ImpressSession cleanly surfaces missing python3-uno without crashing
            sess = impress_drive.ImpressSession(
                home=tmp_path, display=disp, monitor_input=False, user_profile=tmp_path / "lo_prof_sess",
            )
            try:
                r_open = sess.open(deck.name, timeout_s=15.0)
                assert r_open["ok"] is False and "python3-uno" in str(r_open.get("error") or "")
            finally:
                sess.close()
    finally:
        xvfb.terminate()
        try:
            xvfb.wait(timeout=3)
        except subprocess.TimeoutExpired:
            xvfb.kill()


def test_pipe_switch_default_on_and_names_random(monkeypatch):
    monkeypatch.delenv("CRISSA_IMPRESS_PIPE", raising=False)
    assert impress_drive.pipe_on() is True
    monkeypatch.setenv("CRISSA_IMPRESS_PIPE", "0")
    assert impress_drive.pipe_on() is False
    a, b = impress_drive.new_pipe_name(), impress_drive.new_pipe_name()
    assert a != b and a.startswith("crissa-") and len(a) >= 24


@pytest.mark.parametrize("pipe_flag", ["1", "0"])
def test_open_launch_line_pipe_or_socket(tmp_path, monkeypatch, pipe_flag):
    """S7: the default launch line binds a pipe, never a TCP port; 0 keeps the old loopback socket."""
    monkeypatch.setenv("CRISSA_DESKTOP_CONTROL", "1")
    monkeypatch.setenv("CRISSA_IMPRESS_PIPE", pipe_flag)
    monkeypatch.setenv("DISPLAY", ":99")
    deck = _make_sample_deck(tmp_path, "pipe.odp")
    seen = {}

    group_signals = []
    monkeypatch.setattr(impress_drive.os, "killpg", lambda pgid, sig: group_signals.append((pgid, sig)))

    class _P:
        # 12-18: this stand-in had pid 1. The session's close sent SIGTERM to group 1 = every process of
        # the account; it ended the desktop twice (11:57, 15:09). pid 0 names no process; the close must
        # send no group signal for it (asserted at the end).
        pid = 0
        def poll(self): return 0
        def terminate(self): pass
        def kill(self): pass
        def wait(self, timeout=None): return 0

    def fake_popen(argv, **kw):
        seen["argv"] = argv
        seen["kw"] = kw
        return _P()

    monkeypatch.setattr(impress_drive.subprocess, "Popen", fake_popen)
    monkeypatch.setattr(impress_drive, "find_impress_binary", lambda which=None: ["/bin/true"])
    monkeypatch.setattr(impress_drive, "wait_for_pipe", lambda name, timeout_s=15.0: False)
    monkeypatch.setattr(impress_drive, "wait_for_tcp", lambda port, timeout_s=15.0: False)
    sess = impress_drive.ImpressSession(home=tmp_path, monitor_input=False, user_profile=tmp_path / "prof")
    r = sess.open(deck.name, timeout_s=0.2)
    assert r["ok"] is False
    acc = [a for a in seen["argv"] if a.startswith("--accept=")][0]
    if pipe_flag == "1":
        assert acc.startswith("--accept=pipe,name=crissa-") and "socket" not in acc and "port" not in acc
        assert seen["kw"].get("preexec_fn") is not None
        assert (tmp_path / "prof").stat().st_mode & 0o777 == 0o700
    else:
        assert acc.startswith("--accept=socket,host=127.0.0.1,port=")
    sess.close()
    assert group_signals == [], f"a stand-in child was signalled as a group: {group_signals}"


@pytest.mark.parametrize("pid", [1, 0, -1, None, "x"])
def test_group_kill_never_for_pid_one_or_below(pid):
    assert impress_drive.own_group_leader(pid) is False


def test_group_kill_only_for_a_child_leading_its_own_group():
    assert impress_drive.own_group_leader(os.getpid()) is False  # the caller's own group is never the target
    child = subprocess.Popen(["sleep", "30"], start_new_session=True)
    try:
        assert impress_drive.own_group_leader(child.pid) is True
    finally:
        child.kill()
        child.wait(timeout=5)
    same_group = subprocess.Popen(["sleep", "30"])
    try:
        assert impress_drive.own_group_leader(same_group.pid) is False
    finally:
        same_group.kill()
        same_group.wait(timeout=5)


def test_close_ends_a_group_whose_launcher_already_exited(tmp_path, monkeypatch):
    """12-18: the group is recorded at the spawn. A launcher that exits and is reaped while its worker stays (soffice's
    launcher / soffice.bin) is found by the recorded group, not by asking the gone leader at the close."""
    code = "import subprocess;g=subprocess.Popen(['sleep','60']);print(g.pid,flush=True)"
    p = subprocess.Popen([sys.executable, "-c", code], stdout=subprocess.PIPE, text=True, start_new_session=True)
    gpid = int(p.stdout.readline())
    try:
        sess = impress_drive.ImpressSession(home=tmp_path, monitor_input=False, user_profile=tmp_path / "prof")
        sess._proc = p
        sess._pgid = impress_drive._PG.own_group(p)       # what open() records right after the Popen
        assert sess._pgid == p.pid
        p.wait(timeout=5)                                 # the leader is gone and reaped; the worker stays
        os.kill(gpid, 0)
        sess._close_unlocked()
        deadline = time.monotonic() + 4
        alive = True
        while time.monotonic() < deadline and alive:
            try:
                os.kill(gpid, 0)
                time.sleep(0.05)
            except OSError:
                alive = False
        assert not alive, "the worker in the recorded group was left running"
        assert sess._proc is None and sess._pgid == 0
    finally:
        try:
            os.kill(gpid, signal.SIGKILL)
        except OSError:
            pass
        if p.poll() is None:
            p.kill()
            p.wait()
