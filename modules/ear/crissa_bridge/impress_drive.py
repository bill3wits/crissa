"""LAYER A IMPRESS DRIVER + LAYER 2 HUMAN-TAKEOVER MONITOR (build 30 G3, 2026-12-17).

the User's 12-17 ruling (Choice B): desktop control is permitted always (including Office mode), with strict local
confinement:
  - UNO over a private random pipe (CRISSA_IMPRESS_PIPE=1, default; 0 = loopback socket 127.0.0.1:<free_port>); zero outbound network calls.
  - Opens and saves .odp files ONLY under <HOME>/outputs/ (never exports outside outputs/).
  - Automatic <stem>.bak.odp backup created before edits.
  - Immediate stop: voice "Stop" / "Hands off" via ear bridge fast-stop, OR any real mouse/keyboard input
    detected by HumanInputMonitor immediately pauses control and hands Impress back to the User.
  - Kill switch: CRISSA_DESKTOP_CONTROL (default 0 = dark).
"""
from __future__ import annotations

import ctypes
import json
import math
import os
import re
import shutil
import signal
import socket
import subprocess
import threading
import time
from pathlib import Path

from .home import HOME

try:
    from . import crissa_procgroup as _PG        # the pack's vendored copy (the manifest's `vendor`)
except ImportError:                              # the source tree keeps it in lib/
    import sys as _sys0
    _sys0.path.append(str(Path(__file__).resolve().parents[3] / "lib"))
    import crissa_procgroup as _PG

ENV = "CRISSA_DESKTOP_CONTROL"
PIPE_ENV = "CRISSA_IMPRESS_PIPE"  # default 1: UNO over a private pipe (not a loopback TCP port); 0 = the old socket
WORKER_SCRIPT = Path(__file__).resolve().parent / "impress_uno_worker.py"
VALID_SHAPE_KINDS = ("rect", "round_rect", "ellipse", "text", "callout")
_MOUSE_BUTTON_MASK = 0x1F00  # Button1Mask..Button5Mask in X11


def on(env: dict | None = None) -> bool:
    """Kill switch CRISSA_DESKTOP_CONTROL (default 0 = dark until promoted)."""
    e = os.environ if env is None else env
    return str(e.get(ENV, "0")).strip().lower() in ("1", "true", "on", "yes")


def outputs_dir(home: Path | None = None) -> Path:
    base = Path(home) if home is not None else Path(HOME)
    return base / "outputs"


def _slug(name: str) -> str:
    s = re.sub(r"[^a-zA-Z0-9._-]+", "-", str(name or "").strip()).strip("-_.")
    return s[:80]


def safe_deck_path(filename: str, *, home: Path | None = None, must_exist: bool = False) -> Path:
    """Resolve `filename` strictly inside <HOME>/outputs/ with .odp extension. Rejects traversal or external paths."""
    raw = str(filename or "").strip()
    if not raw:
        raise ValueError("a deck filename is required (inside outputs/)")
    out_root = outputs_dir(home).resolve()
    out_root.mkdir(parents=True, exist_ok=True)

    p = Path(raw)
    if p.is_absolute():
        cand = p.resolve()
        if cand.parent != out_root:
            raise ValueError("deck path must stay strictly inside outputs/")
        name = cand.name
    else:
        if ".." in p.parts or len(p.parts) > 1:
            raise ValueError("deck filename must stay inside outputs/ (no parent or subdirectory traversal)")
        name = p.name

    if not name.lower().endswith(".odp"):
        name = _slug(name) + ".odp"
    else:
        stem = _slug(name[:-4])
        if not stem:
            raise ValueError("invalid deck filename")
        name = stem + ".odp"

    resolved = (out_root / name).resolve()
    if resolved.parent != out_root:
        raise ValueError("deck path escaped outputs/")
    if must_exist and not resolved.is_file():
        raise FileNotFoundError(f"deck not found in outputs/: {resolved.name}")
    return resolved


def pipe_on(env: dict | None = None) -> bool:
    """CRISSA_IMPRESS_PIPE (default 1 = a private, unguessable UNO pipe; 0 = loopback socket as before)."""
    e = os.environ if env is None else env
    return str(e.get(PIPE_ENV, "1")).strip().lower() not in ("0", "false", "off", "no")


def new_pipe_name() -> str:
    """A random pipe name: LibreOffice makes OSL_PIPE_<uid>_<name> in the temp dir; the name is not guessable."""
    import secrets
    return "crissa-" + secrets.token_hex(12)


def pipe_path(name: str) -> Path:
    """Where LibreOffice puts the pipe's socket file (sal: /tmp/OSL_PIPE_<uid>_<name>)."""
    return Path("/tmp") / f"OSL_PIPE_{os.getuid()}_{name}"


def wait_for_pipe(name: str, timeout_s: float = 15.0) -> bool:
    end = time.monotonic() + float(timeout_s)
    p = pipe_path(name)
    while time.monotonic() < end:
        if p.exists():
            return True
        time.sleep(0.2)
    return False


def own_group_leader(pid) -> bool:
    """True only for a child that leads its OWN process group (the rule is lib/crissa_procgroup.own_group).

    killpg(1, sig) is kill(-1, sig): every process of the account. A group id of 0 or 1, the caller's
    own group, or a pid that does not lead a group is never signalled as a group. The session records
    the group at the spawn (`_pgid`), not at the close: see ImpressSession.open.
    """
    return bool(_PG.own_group(pid))


def pick_free_port() -> int:
    """Pick an available loopback TCP port on 127.0.0.1."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def find_impress_binary(which=None) -> list[str] | None:
    """Locate LibreOffice Impress executable on this machine."""
    w = which or shutil.which
    lo = w("loimpress")
    if lo:
        return [lo]
    so = w("soffice") or w("libreoffice")
    if so and Path("/usr/lib/libreoffice/program/libsdlo.so").is_file():
        return [so, "--impress"]
    return None


def uno_python_bin(env: dict | None = None, which=None) -> str:
    """Python interpreter used to run impress_uno_worker.py (system /usr/bin/python3 carries Ubuntu's python3-uno)."""
    e = os.environ if env is None else env
    override = str(e.get("CRISSA_UNO_PYTHON") or "").strip()
    if override:
        return override
    if Path("/usr/bin/python3").is_file():
        return "/usr/bin/python3"
    return (which or shutil.which)("python3") or "python3"


def wait_for_tcp(port: int, timeout_s: float = 15.0) -> bool:
    """Wait until 127.0.0.1:<port> accepts a TCP connection."""
    end = time.monotonic() + float(timeout_s)
    while time.monotonic() < end:
        try:
            with socket.create_connection(("127.0.0.1", int(port)), timeout=0.35):
                return True
        except OSError:
            time.sleep(0.2)
    return False


class HumanInputMonitor:
    """Layer 2 dead-man yield: watches X11 pointer/button/keyboard activity on `display` via libX11.so.6.

    Any real mouse movement (>= move_px), mouse button press, or keyboard key press invokes `on_human_input(detail)`
    and pauses monitoring until `reset_baseline()` is called (on explicit User resume). Pure stdlib + ctypes.
    """

    def __init__(self, display: str | None, on_human_input, *, poll_s: float = 0.04, move_px: int = 4) -> None:
        self.display_name = str(display or os.environ.get("DISPLAY") or "").strip()
        self.on_human_input = on_human_input
        self.poll_s = max(0.015, float(poll_s))
        self.move_px = max(1, int(move_px))
        self._stop = threading.Event()
        self._armed = threading.Event()
        self._reset_req = threading.Event()
        self._thread: threading.Thread | None = None
        self._running = False

    @property
    def running(self) -> bool:
        return self._running

    def start(self) -> bool:
        if not self.display_name:
            return False
        if self._thread is not None and self._thread.is_alive():
            self.reset_baseline()
            return True
        try:
            ctypes.CDLL("libX11.so.6")
        except OSError:
            return False
        self._stop.clear()
        self._armed.set()
        self._reset_req.set()
        self._thread = threading.Thread(target=self._loop, name="impress-human-yield", daemon=True)
        self._thread.start()
        return True

    def disarm(self) -> None:
        self._armed.clear()

    def reset_baseline(self) -> None:
        self._reset_req.set()
        self._armed.set()

    def stop(self) -> None:
        self._stop.set()
        self._armed.clear()
        t = self._thread
        if t is not None and t.is_alive():
            t.join(timeout=1.0)
        self._thread = None
        self._running = False

    def _loop(self) -> None:
        from ctypes import byref, c_char, c_char_p, c_int, c_uint, c_ulong, c_void_p
        try:
            x11 = ctypes.CDLL("libX11.so.6")
        except OSError:
            return
        x11.XOpenDisplay.restype = c_void_p
        x11.XOpenDisplay.argtypes = [c_char_p]
        x11.XDefaultRootWindow.restype = c_ulong
        x11.XDefaultRootWindow.argtypes = [c_void_p]
        x11.XQueryPointer.restype = c_int
        x11.XQueryPointer.argtypes = [
            c_void_p, c_ulong, ctypes.POINTER(c_ulong), ctypes.POINTER(c_ulong),
            ctypes.POINTER(c_int), ctypes.POINTER(c_int), ctypes.POINTER(c_int), ctypes.POINTER(c_int),
            ctypes.POINTER(c_uint),
        ]
        x11.XQueryKeymap.restype = c_int
        x11.XQueryKeymap.argtypes = [c_void_p, c_char * 32]
        x11.XCloseDisplay.argtypes = [c_void_p]

        dpy = x11.XOpenDisplay(self.display_name.encode("utf-8"))
        if not dpy:
            return
        self._running = True
        root = x11.XDefaultRootWindow(dpy)
        root_ret, child_ret = c_ulong(), c_ulong()
        rx, ry, wx, wy = c_int(), c_int(), c_int(), c_int()
        mask = c_uint()
        keymap = (c_char * 32)()

        def _sample():
            x11.XQueryPointer(dpy, root, byref(root_ret), byref(child_ret), byref(rx), byref(ry), byref(wx), byref(wy), byref(mask))
            x11.XQueryKeymap(dpy, keymap)
            return rx.value, ry.value, mask.value & _MOUSE_BUTTON_MASK, bytes(keymap)

        try:
            base_x, base_y, base_btn, base_keys = _sample()
            self._reset_req.clear()
            while not self._stop.is_set():
                time.sleep(self.poll_s)
                if self._stop.is_set():
                    break
                if self._reset_req.is_set():
                    base_x, base_y, base_btn, base_keys = _sample()
                    self._reset_req.clear()
                    continue
                if not self._armed.is_set():
                    continue
                cx, cy, cbtn, ckeys = _sample()
                reason = ""
                if math.hypot(cx - base_x, cy - base_y) >= self.move_px:
                    reason = f"mouse moved ({base_x},{base_y} -> {cx},{cy})"
                elif cbtn and cbtn != base_btn:
                    reason = "mouse button pressed"
                elif ckeys != base_keys and any(b != 0 for b in ckeys):
                    reason = "keyboard key pressed"
                if reason:
                    self._armed.clear()
                    try:
                        self.on_human_input(reason)
                    except Exception:  # noqa: BLE001
                        pass
        finally:
            self._running = False
            try:
                x11.XCloseDisplay(dpy)
            except Exception:  # noqa: BLE001
                pass


class _SubprocessUnoBackend:
    """JSON-lines IPC wrapper around `impress_uno_worker.py` running under system Python."""

    def __init__(self, port: int, deck_path: Path, *, uno_python: str | None = None, timeout_s: float = 15.0, pipe: str = "") -> None:
        py = uno_python or uno_python_bin()
        conn = ["--pipe", pipe] if pipe else ["--port", str(int(port))]
        self._lock = threading.Lock()
        self._proc = subprocess.Popen(
            [py, str(WORKER_SCRIPT), *conn, "--deck", str(deck_path), "--timeout", str(timeout_s)],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            text=True, bufsize=1,
        )
        hello = self._read_reply(timeout_s=timeout_s + 2.0)
        if not hello.get("ok"):
            self.close()
            raise RuntimeError(str(hello.get("error") or "UNO worker failed to connect"))
        self.initial_state = hello.get("state") or {}

    def _read_reply(self, timeout_s: float = 15.0) -> dict:
        assert self._proc.stdout is not None
        out: list[str] = []

        def _reader() -> None:
            ln = self._proc.stdout.readline()  # type: ignore[union-attr]
            if ln:
                out.append(ln)

        t = threading.Thread(target=_reader, daemon=True)
        t.start()
        t.join(timeout=timeout_s)
        if not out:
            err = ""
            if self._proc.poll() is not None and self._proc.stderr is not None:
                try:
                    err = self._proc.stderr.read().strip()[:240]
                except OSError:
                    pass
            return {"ok": False, "error": err or "UNO worker timed out"}
        try:
            return json.loads(out[0])
        except ValueError:
            return {"ok": False, "error": f"bad UNO worker reply: {out[0][:120]}"}

    def call(self, req: dict, timeout_s: float = 15.0) -> dict:
        with self._lock:
            if self._proc.poll() is not None or self._proc.stdin is None:
                return {"ok": False, "error": "UNO worker is no longer running"}
            self._proc.stdin.write(json.dumps(req, ensure_ascii=False) + "\n")
            self._proc.stdin.flush()
            return self._read_reply(timeout_s=timeout_s)

    def close(self) -> None:
        try:
            if self._proc.poll() is None and self._proc.stdin is not None:
                self._proc.stdin.write('{"op":"quit"}\n')
                self._proc.stdin.flush()
                self._proc.wait(timeout=2.0)
        except Exception:  # noqa: BLE001
            pass
        if self._proc.poll() is None:
            self._proc.terminate()
            try:
                self._proc.wait(timeout=2.0)
            except subprocess.TimeoutExpired:
                self._proc.kill()


class ImpressSession:
    """Single active Layer A Impress driving session with loopback UNO, backup safety, and human-yield pause."""

    def __init__(self, *, home: Path | None = None, backend_factory=None, display: str | None = None,
                 monitor_input: bool = True, user_profile: Path | None = None) -> None:
        self.home = Path(home) if home is not None else Path(HOME)
        self._backend_factory = backend_factory
        self._display_override = display
        self._monitor_input = bool(monitor_input)
        self._user_profile = user_profile
        self._lock = threading.Lock()
        self._proc: subprocess.Popen | None = None
        self._pgid: int = 0      # its own process group, recorded at the spawn; 0 = none (the one process only)
        self._backend = None
        self._monitor: HumanInputMonitor | None = None
        self._port: int = 0
        self._deck_path: Path | None = None
        self._backup_path: Path | None = None
        self._paused: bool = False
        self._pause_reason: str = ""
        self._paused_at: float = 0.0
        self._audit_log: list[dict] = []

    @property
    def active(self) -> bool:
        return self._backend is not None

    @property
    def paused(self) -> bool:
        return self._paused

    @property
    def pause_reason(self) -> str:
        return self._pause_reason

    @property
    def port(self) -> int:
        return self._port

    @property
    def deck_path(self) -> Path | None:
        return self._deck_path

    def _record_audit(self, op: str, detail: str, ok: bool) -> None:
        entry = {
            "at": round(time.time(), 3),
            "op": op,
            "file": self._deck_path.name if self._deck_path else "",
            "ok": bool(ok),
            "detail": str(detail)[:180],
        }
        self._audit_log = (self._audit_log + [entry])[-50:]

    def pause(self, reason: str = "stopped by User") -> dict:
        """Immediately pause Crissa's edits and hand Impress control back to the User."""
        with self._lock:
            self._paused = True
            self._pause_reason = str(reason or "stopped by User")[:120]
            self._paused_at = time.time()
            if self._monitor is not None:
                self._monitor.disarm()
            self._record_audit("pause", self._pause_reason, True)
            return {
                "ok": True,
                "paused": True,
                "reason": self._pause_reason,
                "active": self._backend is not None,
            }

    def resume(self) -> dict:
        """Resume after explicit User instruction; resets X11 baseline so prior cursor position doesn't re-trigger."""
        with self._lock:
            if self._backend is None:
                return {"ok": False, "error": "no Impress deck is open"}
            self._paused = False
            self._pause_reason = ""
            if self._monitor is not None:
                self._monitor.reset_baseline()
            self._record_audit("resume", "resumed by User", True)
            return {"ok": True, "paused": False, "active": True}

    def _on_human_input(self, detail: str) -> None:
        self.pause(f"human input ({detail})")

    def _ensure_backup(self, deck: Path) -> Path | None:
        bak = deck.with_name(deck.stem + ".bak.odp")
        if deck.is_file() and not bak.is_file():
            shutil.copy2(deck, bak)
            return bak
        return bak if bak.is_file() else None

    def open(self, filename: str, *, create_if_missing: bool = False, timeout_s: float = 15.0) -> dict:
        """Open a .odp deck from <HOME>/outputs/ in a visible Impress window with loopback UNO."""
        deck = safe_deck_path(filename, home=self.home, must_exist=not create_if_missing)
        if not deck.is_file() and create_if_missing:
            import sys as _sys
            lib_dir = str(Path(__file__).resolve().parents[3] / "lib")
            if lib_dir not in _sys.path:
                _sys.path.insert(0, lib_dir)
            import crissa_deck_export
            crissa_deck_export.export_odp(
                {"mode": "slide", "title": deck.stem, "slides": [{"title": deck.stem, "objects": []}]},
                out_dir=outputs_dir(self.home),
                filename=deck.name,
            )

        with self._lock:
            self._close_unlocked()
            self._deck_path = deck
            self._backup_path = self._ensure_backup(deck)
            self._paused = False
            self._pause_reason = ""

            if self._backend_factory is not None:
                self._port = pick_free_port()
                self._backend = self._backend_factory(self._port, deck)
                st = self._backend.call({"op": "state"})
                if self._monitor_input and (self._display_override or os.environ.get("DISPLAY")):
                    self._monitor = HumanInputMonitor(self._display_override, self._on_human_input)
                    self._monitor.start()
                self._record_audit("open", deck.name, bool(st.get("ok")))
                return self._decorate_reply(st)

            cmd_bin = find_impress_binary()
            if not cmd_bin:
                self._record_audit("open", "libreoffice-impress not installed", False)
                return {"ok": False, "error": "LibreOffice Impress is not installed (run: sudo apt install libreoffice-impress)"}

            disp = self._display_override or os.environ.get("DISPLAY") or ""
            if not disp and not os.environ.get("WAYLAND_DISPLAY"):
                return {"ok": False, "error": "no display (DISPLAY/WAYLAND_DISPLAY) available to open a visible Impress window"}

            use_pipe = pipe_on()
            pipe = new_pipe_name() if use_pipe else ""
            port = 0 if use_pipe else pick_free_port()
            prof = self._user_profile or (self.home / "impress-profile")
            prof.mkdir(parents=True, exist_ok=True)
            if use_pipe:
                try:
                    os.chmod(prof, 0o700)
                except OSError:
                    pass
            env = dict(os.environ)
            if self._display_override:
                env["DISPLAY"] = self._display_override
            if os.environ.get("CRISSA_IMPRESS_NATIVE_WAYLAND", "").strip().lower() not in ("1", "true", "on", "yes"):
                # her Impress always opens through XWayland: the human-input monitor (XQueryPointer / XQueryKeymap) cannot see
                # a native Wayland window, so his mouse over it would never pause her ('XWayland is fine', his ruling)
                env["GDK_BACKEND"] = "x11"
                env["SAL_USE_VCLPLUGIN"] = "gtk3"
                env.pop("WAYLAND_DISPLAY", None)
                env.pop("XDG_SESSION_TYPE", None)

            argv = list(cmd_bin) + [
                "--norestore", "--nologo", "--nofirststartwizard",
                f"-env:UserInstallation=file://{prof.resolve()}",
                (f"--accept=pipe,name={pipe};urp;StarOffice.ComponentContext" if use_pipe
                 else f"--accept=socket,host=127.0.0.1,port={port};urp;StarOffice.ComponentContext"),
                str(deck),
            ]
            def _umask_private() -> None:
                os.umask(0o077)  # the pipe's socket file is created 0600: only this user can connect
            self._proc = subprocess.Popen(argv, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                          start_new_session=True, preexec_fn=_umask_private if use_pipe else None)
            # recorded NOW: at the close a launcher that has exited (soffice's) can no longer be asked for its group
            self._pgid = _PG.own_group(self._proc)
            where = "a private pipe" if use_pipe else f"127.0.0.1:{port}"
            if not (wait_for_pipe(pipe, timeout_s=timeout_s) if use_pipe else wait_for_tcp(port, timeout_s=timeout_s)):
                self._close_unlocked()
                return {"ok": False, "error": f"LibreOffice Impress did not open UNO on {where} within {timeout_s:.0f}s"}
            self._port = port

            try:
                self._backend = _SubprocessUnoBackend(port, deck, timeout_s=timeout_s, pipe=pipe)
            except Exception as exc:  # noqa: BLE001
                # Keep the visible Impress window open for the User or clean up cleanly
                self._close_unlocked()
                self._record_audit("open", str(exc), False)
                return {"ok": False, "error": str(exc)}

            if self._monitor_input and disp:
                self._monitor = HumanInputMonitor(disp, self._on_human_input)
                self._monitor.start()

            st = {"ok": True, "state": self._backend.initial_state}
            self._record_audit("open", f"{deck.name} on {where}", True)
            return self._decorate_reply(st)

    def _decorate_reply(self, reply: dict) -> dict:
        out = dict(reply or {})
        out["file"] = self._deck_path.name if self._deck_path else ""
        out["port"] = self._port
        out["paused"] = self._paused
        if self._pause_reason:
            out["pause_reason"] = self._pause_reason
        if self._backup_path:
            out["backup"] = self._backup_path.name
        return out

    def _require_ready(self, *, mutating: bool) -> dict | None:
        if self._backend is None:
            return {"ok": False, "error": "no Impress deck is open; call open first"}
        if mutating and self._paused:
            return {
                "ok": False,
                "paused": True,
                "pause_reason": self._pause_reason,
                "error": f"PAUSED: control was handed back to the User ({self._pause_reason}). "
                         "Do not edit Impress until the User asks you to resume.",
            }
        return None

    def state(self) -> dict:
        with self._lock:
            err = self._require_ready(mutating=False)
            if err:
                return err
            return self._decorate_reply(self._backend.call({"op": "state"}))

    def select_slide(self, slide: int) -> dict:
        with self._lock:
            err = self._require_ready(mutating=True)
            if err:
                return err
            r = self._backend.call({"op": "select_slide", "slide": int(slide)})
            self._record_audit("select_slide", f"slide={slide}", bool(r.get("ok")))
            return self._decorate_reply(r)

    def add_shape(self, *, kind: str = "rect", x_cm: float = 2.0, y_cm: float = 3.0, w_cm: float = 6.5, h_cm: float = 2.8,
                  text: str = "", name: str = "", fill_color: str = "", text_color: str = "", line_color: str = "",
                  slide: int | None = None) -> dict:
        k = str(kind or "rect").strip().lower()
        if k not in VALID_SHAPE_KINDS:
            return {"ok": False, "error": f"kind must be one of {', '.join(VALID_SHAPE_KINDS)}"}
        with self._lock:
            err = self._require_ready(mutating=True)
            if err:
                return err
            req = {
                "op": "add_shape", "kind": k, "x_cm": float(x_cm), "y_cm": float(y_cm),
                "w_cm": float(w_cm), "h_cm": float(h_cm), "text": str(text or "")[:1000],
                "name": str(name or "")[:64], "fill_color": fill_color, "text_color": text_color,
                "line_color": line_color,
            }
            if slide is not None:
                req["slide"] = int(slide)
            r = self._backend.call(req)
            self._record_audit("add_shape", f"{k} {name or ''}", bool(r.get("ok")))
            return self._decorate_reply(r)

    def move_shape(self, *, name: str = "", shape_index: int | None = None,
                   x_cm: float | None = None, y_cm: float | None = None,
                   w_cm: float | None = None, h_cm: float | None = None) -> dict:
        if not name and shape_index is None:
            return {"ok": False, "error": "move_shape requires shape name or shape_index"}
        with self._lock:
            err = self._require_ready(mutating=True)
            if err:
                return err
            req: dict = {"op": "move_shape", "name": str(name or ""), "shape_index": shape_index}
            if x_cm is not None:
                req["x_cm"] = float(x_cm)
            if y_cm is not None:
                req["y_cm"] = float(y_cm)
            if w_cm is not None:
                req["w_cm"] = float(w_cm)
            if h_cm is not None:
                req["h_cm"] = float(h_cm)
            r = self._backend.call(req)
            self._record_audit("move_shape", f"{name or shape_index}", bool(r.get("ok")))
            return self._decorate_reply(r)

    def edit_text(self, *, text: str, name: str = "", shape_index: int | None = None, text_color: str = "") -> dict:
        if not name and shape_index is None:
            return {"ok": False, "error": "edit_text requires shape name or shape_index"}
        with self._lock:
            err = self._require_ready(mutating=True)
            if err:
                return err
            r = self._backend.call({
                "op": "edit_text", "name": str(name or ""), "shape_index": shape_index,
                "text": str(text or "")[:2000], "text_color": text_color,
            })
            self._record_audit("edit_text", f"{name or shape_index}", bool(r.get("ok")))
            return self._decorate_reply(r)

    def save(self, filename: str = "") -> dict:
        """Save the open deck in place or under a new confined filename strictly inside <HOME>/outputs/."""
        with self._lock:
            err = self._require_ready(mutating=True)
            if err:
                return err
            target_path = ""
            if filename:
                p = safe_deck_path(filename, home=self.home, must_exist=False)
                target_path = str(p)
                self._deck_path = p
            r = self._backend.call({"op": "save", "path": target_path})
            self._record_audit("save", self._deck_path.name if self._deck_path else "", bool(r.get("ok")))
            return self._decorate_reply(r)

    def _close_unlocked(self) -> None:
        if self._monitor is not None:
            self._monitor.stop()
            self._monitor = None
        if self._backend is not None:
            try:
                self._backend.close()
            except Exception:  # noqa: BLE001
                pass
            self._backend = None
        if self._proc is not None:
            _PG.end_group(self._pgid, self._proc, term_wait_s=3.0)
            try:
                self._proc.wait(timeout=1.0)
            except Exception:  # noqa: BLE001
                pass
            self._proc = None
            self._pgid = 0
        self._port = 0
        self._paused = False
        self._pause_reason = ""

    def close(self) -> dict:
        with self._lock:
            self._close_unlocked()
            self._record_audit("close", "closed", True)
            return {"ok": True, "closed": True}
