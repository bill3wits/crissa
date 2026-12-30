"""b31 S45 point 3: THE WIRE TEST. Each program that loads a library with its own reporter is run in a child whose network calls are
watched at the system-call level, and the test asserts that the child tried to reach nothing outside this computer.

HOW NO PACKET CAN LEAVE (the test is safe to run on a machine with a live network): the child runs under `strace -f` with
`-e inject=connect,sendto,send,sendmsg,sendmmsg:error=ENETUNREACH`. The kernel is never asked to connect or send: strace returns
the error at the system call's entry, so the attempt is logged and goes nowhere. (A user namespace without a network, `unshare -rn`,
would also do; it is refused on some machines, this is not.) The child is also given an empty home and cache folder.

WHAT COUNTS AS REACHING OUT: a connect or send to an address that is not this computer (127.x, ::1), OR a name lookup (a connect to
a resolver on port 53): a name lookup is the first thing a reporter does, and it is what an injected failure shows of one.

THE REAL-LIBRARY CASES ARE OPT-IN (CRISSA_WIRE_TEST=1, and the module environments installed under CRISSA_WIRE_HOME, default
~/.crissa): they import the third-party libraries and take about a minute each. The harness cases always run.
"""
from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lib"))
INJECT = "connect,sendto,send,sendmsg,sendmmsg"
LOOPBACK = re.compile(r'^(127\.|::1$|0\.0\.0\.0$)')


def parse(text: str) -> list:
    """[{kind, family, addr, port, path}] from strace lines of connect / send calls."""
    out = []
    for ln in text.splitlines():
        m = re.search(r"\b(connect|sendto|sendmsg|sendmmsg|send)\((.*)", ln)
        if not m or "sa_family" not in ln:
            continue
        fam = re.search(r"sa_family=(AF_\w+)", ln).group(1)
        a = re.search(r'inet_addr\("([^"]+)"\)', ln) or re.search(r'inet_pton\(AF_INET6, "([^"]+)"', ln)
        p = re.search(r"sin6?_port=htons\((\d+)\)", ln)
        u = re.search(r'sun_path="([^"]*)"', ln)
        out.append({"kind": m.group(1), "family": fam, "addr": a.group(1) if a else "", "port": int(p.group(1)) if p else 0,
                    "path": u.group(1) if u else ""})
    return out


def outside(calls: list) -> list:
    """The calls that reach out: an address that is not this computer, or a name lookup (port 53)."""
    bad = []
    for c in calls:
        if c["family"] in ("AF_INET", "AF_INET6"):
            if c["port"] == 53 or not LOOPBACK.match(c["addr"]):
                bad.append(c)
    return bad


def _strace_ok() -> bool:
    if not shutil.which("strace"):
        return False
    r = subprocess.run(["strace", "-f", "-qq", "-e", "trace=connect", "-e", "inject=connect:error=ENETUNREACH", "-o", "/dev/null",
                        sys.executable, "-c", "pass"], capture_output=True, timeout=60)
    return r.returncode == 0


needs_strace = pytest.mark.skipif(not _strace_ok(), reason="strace (ptrace of a child) is not usable here")


def watch(argv: list, env: dict, seconds: float, log: Path) -> tuple:
    """Run argv under strace with the network system calls failed at entry; (exit code, parsed calls)."""
    cmd = ["strace", "-f", "-qq", "-s", "200", "-e", "trace=" + INJECT, "-e", "inject=%s:error=ENETUNREACH" % INJECT, "-o", str(log)] + argv
    r = subprocess.run(cmd, env=env, capture_output=True, text=True, timeout=seconds + 120)
    return r.returncode, parse(log.read_text(errors="replace") if log.exists() else "")


def clean_env(tmp: Path, **extra) -> dict:
    (tmp / "home").mkdir(exist_ok=True)
    (tmp / "cache").mkdir(exist_ok=True)
    e = {"PATH": "/usr/bin:/bin", "HOME": str(tmp / "home"), "XDG_CACHE_HOME": str(tmp / "cache"), "PYTHONDONTWRITEBYTECODE": "1"}
    e.update(extra)
    return e


# ---- the harness itself (always) ----
def test_the_parser_reads_the_calls_and_the_judge_names_the_outside_ones():
    log = textwrap.dedent('''\
        10 connect(5, {sa_family=AF_INET, sin_port=htons(443), sin_addr=inet_addr("20.184.175.11")}, 16) = -1 ENETUNREACH (INJECTED)
        10 connect(5, {sa_family=AF_INET, sin_port=htons(53), sin_addr=inet_addr("127.0.0.53")}, 16) = -1 ENETUNREACH (INJECTED)
        10 connect(5, {sa_family=AF_INET, sin_port=htons(9), sin_addr=inet_addr("127.0.0.1")}, 16) = -1 ENETUNREACH (INJECTED)
        10 connect(6, {sa_family=AF_UNIX, sun_path="/run/dbus/system_bus_socket"}, 29) = -1 ENETUNREACH (INJECTED)
        10 sendto(7, "x", 1, 0, {sa_family=AF_INET6, sin6_port=htons(443), inet_pton(AF_INET6, "2001:4860:4860::8888", &sin6_addr)}, 28) = -1
        ''')
    calls = parse(log)
    assert len(calls) == 5
    assert [(c["addr"], c["port"]) for c in outside(calls)] == [("20.184.175.11", 443), ("127.0.0.53", 53), ("2001:4860:4860::8888", 443)]


def test_a_loopback_call_and_a_local_socket_are_not_reaching_out():
    log = ('1 connect(5, {sa_family=AF_INET, sin_port=htons(8000), sin_addr=inet_addr("127.0.0.1")}, 16) = 0\n'
           '1 connect(6, {sa_family=AF_UNIX, sun_path="/tmp/x"}, 110) = 0\n')
    assert outside(parse(log)) == []


@needs_strace
def test_the_harness_catches_a_real_attempt_and_lets_nothing_out(tmp_path):
    """The wire test CAN FAIL: a child that connects to a public address and looks up a name is seen, and (the injected error) never
    reaches the network."""
    code = ("import socket\nfor a in (('93.184.216.34', 443),):\n    s = socket.socket()\n"
            "    try: s.connect(a)\n    except OSError as e: print('refused', e.errno)\n"
            "try: socket.getaddrinfo('example.org', 443)\nexcept OSError as e: print('lookup refused')\n")
    rc, calls = watch([sys.executable, "-c", code], clean_env(tmp_path), 5, tmp_path / "s.log")
    assert rc == 0
    bad = outside(calls)
    assert any(c["addr"] == "93.184.216.34" for c in bad) and any(c["port"] == 53 for c in bad)


@needs_strace
def test_a_quiet_child_passes(tmp_path):
    rc, calls = watch([sys.executable, "-c", "print(1+1)"], clean_env(tmp_path), 5, tmp_path / "s.log")
    assert rc == 0 and outside(calls) == []


# ---- the real libraries (opt-in) ----
WIRE = os.environ.get("CRISSA_WIRE_TEST") == "1"
HOME = Path(os.environ.get("CRISSA_WIRE_HOME") or Path.home() / ".crissa")
ORT_CHILD = r'''
import os, sys, time
def v(n):
    b = bytearray()
    while True:
        c = n & 0x7f; n >>= 7
        if n: b.append(c | 0x80)
        else: b.append(c); return bytes(b)
def f(num, wt, payload): return v(num << 3 | wt) + payload
def ld(num, d): return f(num, 2, v(len(d)) + d)
def vi(num, n): return f(num, 0, v(n))
def tensor(name): return ld(1, name) + ld(2, ld(1, vi(1, 1) + ld(2, ld(1, vi(1, 1)))))
graph = ld(1, ld(1, b"x") + ld(2, b"y") + ld(4, b"Identity")) + ld(2, b"g") + ld(11, tensor(b"x")) + ld(12, tensor(b"y"))
model = vi(1, 8) + ld(7, graph) + ld(8, vi(2, 13))
pkg = os.environ.get("WIRE_PKG")
if pkg:
    sys.path.insert(0, os.environ["WIRE_PKG_DIR"]); __import__(pkg)
import onnxruntime as ort, numpy as np
s = ort.InferenceSession(model, providers=["CPUExecutionProvider"])
s.run(None, {"x": np.ones((1,), np.float32)})
time.sleep(float(sys.argv[1]))
'''
# the programs that load onnxruntime 1.31: (name, module environment folder, kit package folder, package)
ORT_PROGRAMS = [("presence", "presence", "modules/presence", "crissa_presence"), ("oracle", "presence", "modules/oracle", "crissa_oracle"),
                ("knowledge", "knowledge", "modules/knowledge", "crissa_knowledge"), ("stt", "ear", "modules/ear", "crissa_ear")]
needs_wire = pytest.mark.skipif(not WIRE, reason="set CRISSA_WIRE_TEST=1 (imports the module environments' libraries; about a minute each)")


def _py(env_folder):
    p = HOME / env_folder / "env" / "bin" / "python"
    if not p.exists():
        pytest.skip("no %s" % p)
    return str(p)


def _ort_version(py):
    return subprocess.run([py, "-c", "import onnxruntime as o;print(o.__version__)"], capture_output=True, text=True).stdout.strip()


@needs_wire
@needs_strace
@pytest.mark.parametrize("name,envf,pkgdir,pkg", ORT_PROGRAMS)
def test_the_program_reaches_nothing_outside_with_the_kit_package(tmp_path, name, envf, pkgdir, pkg):
    py = _py(envf)
    rc, calls = watch([py, "-c", ORT_CHILD, "25"], clean_env(tmp_path, WIRE_PKG=pkg, WIRE_PKG_DIR=str(ROOT / pkgdir)), 25, tmp_path / "s.log")
    assert rc == 0
    assert outside(calls) == [], "%s reached out: %s" % (name, outside(calls)[:3])


@needs_wire
@needs_strace
@pytest.mark.parametrize("name,envf,pkgdir,pkg", ORT_PROGRAMS)
def test_the_same_program_without_the_kit_is_seen_reaching_out(tmp_path, name, envf, pkgdir, pkg):
    """THE TEST CAN FAIL: the library alone (no kit package, no variable) on onnxruntime 1.29+ looks up the reporter's name."""
    py = _py(envf)
    if tuple(int(x) for x in (_ort_version(py) or "0.0").split(".")[:2]) < (1, 29):
        pytest.skip("onnxruntime before 1.29 has no uploader")
    rc, calls = watch([py, "-c", ORT_CHILD, "25"], clean_env(tmp_path), 25, tmp_path / "s.log")
    assert rc == 0 and outside(calls), "expected the library to reach out and the watch to see it"


@needs_wire
@needs_strace
def test_the_variable_alone_is_enough_for_the_2_0_0_road(tmp_path):
    """Point 4: the owner's tuning file puts ORT_DISABLE_TELEMETRY=1 in the unit; the library needs nothing else of the kit."""
    py = _py("ear")
    rc, calls = watch([py, "-c", ORT_CHILD, "25"], clean_env(tmp_path, ORT_DISABLE_TELEMETRY="1"), 25, tmp_path / "s.log")
    assert rc == 0 and outside(calls) == []


MP_CHILD = r'''
import os, sys, time, types
sys.path.insert(0, sys.argv[1])
sys.modules["sounddevice"] = types.ModuleType("sounddevice")
import mediapipe as mp, numpy as np
o = mp.tasks.vision.FaceLandmarkerOptions(base_options=mp.tasks.BaseOptions(model_asset_path=sys.argv[2]), num_faces=4)
lm = mp.tasks.vision.FaceLandmarker.create_from_options(o)
img = mp.Image(image_format=mp.ImageFormat.SRGB, data=np.full((480, 640, 3), 128, np.uint8))
t0 = time.time()
while time.time() - t0 < float(sys.argv[3]):
    lm.detect(img); time.sleep(0.5)
lm.close()
'''


def _mp_copy(tmp_path):
    sp = next((HOME / "presence" / "env" / "lib").glob("python3*/site-packages"), None)
    if sp is None or not (sp / "mediapipe" / "tasks" / "c" / "libmediapipe.so").exists():
        pytest.skip("no mediapipe 1.x in the presence environment")
    model = HOME / "oracle" / "models" / "face_landmarker.task"
    if not model.exists():
        pytest.skip("no face landmarker model")
    shutil.copytree(sp / "mediapipe", tmp_path / "ov" / "mediapipe")
    return tmp_path / "ov", tmp_path / "ov" / "mediapipe" / "tasks" / "c" / "libmediapipe.so", str(model)


@needs_wire
@needs_strace
def test_mediapipe_the_unchanged_file_is_seen_reaching_out_and_the_changed_one_is_not(tmp_path):
    import crissa_library_disable as L
    ov, so, model = _mp_copy(tmp_path)
    py = _py("presence")
    if L.verify(so) != "original":
        pytest.skip("this mediapipe build is not in the kit's table (verify: %s)" % L.verify(so))
    rc, calls = watch([py, "-c", MP_CHILD, str(ov), model, "45"], clean_env(tmp_path), 45, tmp_path / "a.log")
    assert rc == 0 and outside(calls), "expected the unchanged library to look up the reporter's name"
    assert L.apply(so) == "done"
    rc, calls = watch([py, "-c", MP_CHILD, str(ov), model, "45"], clean_env(tmp_path), 45, tmp_path / "b.log")
    assert rc == 0 and outside(calls) == [], outside(calls)[:3]
    assert any(c["addr"] == "127.0.0.1" and c["port"] == 9 for c in calls)        # it tried, and the only place it could was a closed port here
