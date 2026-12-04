#!/usr/bin/env python3
"""Build FlashHead's drawing-service environment from the pinned list (G1, 2026-11-24; the faster base).

The service runs on the trial's environment today (PyTorch 2.7.1, CUDA 12.8). The faster base (0.58 s a chunk on the fast
clean route against 0.87) needs PyTorch 2.10+ on CUDA 13 with torchao: this builds that environment FROM THE LOCK
(config/flashhead-locks/flashhead-linux-x86_64-cu130-py311.txt: the exact packages af measured on), with uv, into the
folder named by --dir (or the config key `env_dir` of config/house-flashhead.json). Never a copied venv.

  --offline   install only from uv's own cache (nothing downloaded; refuses if a package is not cached)
  --sage      ALSO SageAttention, pinned (SAGE_PIN; 2026-11-25, his go "yes sageattention"; OFF by default until its
              numbers and her look pass). The Triton build (no CUDA compile); FlashHead's attention uses it whenever it is
              importable. Licence: the repo Apache-2.0, the 1.0.6 package's metadata BSD 3-Clause (G6).
  --dry-run   print the commands, do nothing

It refuses a folder that is already there and not empty, and after the install it checks the versions that matter
(torch, torchao, triton, torchvision) against the lock and that torchao can squeeze (its MXFP8 config imports). The
FlashHead code itself (repo, weights) is not part of the environment: the service reads them from its config.

usage: scripts/flashhead-env-setup.py [--dir DIR] [--offline] [--dry-run]
"""
from __future__ import annotations

import argparse
import json
import pathlib
import shutil
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
LOCK = ROOT / "config" / "flashhead-locks" / "flashhead-linux-x86_64-cu130-py311.txt"
PYTHON = "3.11"
TORCH_INDEX = "https://download.pytorch.org/whl/cu130"
PYPI = "https://pypi.org/simple"
# THE KIT'S CARRIED WHEELS (2026-12-03): PyPI removed mediapipe 0.10.9, the version the lock pins (the drawn head uses it
# for one face box, its start still's crop); the kit carries that wheel here (SHA256SUMS beside it) and the install takes it
# as a --find-links source. No folder, no wheel, or a sum that does not match = the command of before, byte for byte.
WHEELS = ROOT / "config" / "flashhead-locks" / "wheels"
CHECK = ("torch", "torchao", "triton", "torchvision")
CHECK_CODE = ("import json, torch, torchao, triton, torchvision; "
              "from torchao.prototype.mx_formats.inference_workflow import MXDynamicActivationMXWeightConfig; "
              "print(json.dumps({'torch': torch.__version__, 'torchao': torchao.__version__, 'triton': triton.__version__, "
              "'torchvision': torchvision.__version__, 'cuda': torch.version.cuda}))")


def lock_versions(text: str) -> dict:
    """{package: version} of the lock's pinned lines."""
    out = {}
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "==" not in line:
            continue
        name, ver = line.split("==", 1)
        out[name.strip().lower()] = ver.strip()
    return out


SAGE_PIN = "sageattention==1.0.6"


def carried_wheels_problem() -> str:
    """'' when WHEELS holds at least one wheel and every wheel there matches its line in SHA256SUMS; else why not
    ('none' when there is no folder or no wheel: then no --find-links is added)."""
    import hashlib  # noqa: PLC0415
    wheels = sorted(WHEELS.glob("*.whl")) if WHEELS.is_dir() else []
    if not wheels:
        return "none"
    sums = {}
    try:
        for line in (WHEELS / "SHA256SUMS").read_text().splitlines():
            parts = line.split()
            if len(parts) == 2:
                sums[parts[1]] = parts[0]
    except OSError:
        return "no SHA256SUMS beside the carried wheels"
    for w in wheels:
        if sums.get(w.name) != hashlib.sha256(w.read_bytes()).hexdigest():
            return "%s does not match its SHA256SUMS line" % w.name
    return ""


def commands(env_dir: pathlib.Path, offline: bool, uv: str = "uv", sage: bool = False) -> list:
    py = env_dir / "bin" / "python"
    venv = [uv, "venv", "--python", PYTHON, str(env_dir)]
    inst = [uv, "pip", "install", "--python", str(py), "-r", str(LOCK), "--index-url", PYPI, "--extra-index-url",
            TORCH_INDEX, "--index-strategy", "unsafe-best-match"]
    if offline:
        venv.append("--offline")
        inst.append("--offline")
    if carried_wheels_problem() == "":
        inst += ["--find-links", str(WHEELS)]
    out = [venv, inst]
    if sage:
        out.append([uv, "pip", "install", "--python", str(py), "--no-deps", SAGE_PIN, "--index-url", PYPI]
                   + (["--offline"] if offline else []))
    return out


def compare(got: dict, lock: dict) -> list:
    """[plain mismatch lines] for the packages that matter ([] = all as locked)."""
    out = []
    for k in CHECK:
        want = lock.get(k)
        have = got.get(k)
        if want is None:
            continue
        if have != want:
            out.append("%s is %s, the lock says %s" % (k, have, want))
    return out


def env_dir_from_config() -> str:
    try:
        return str(json.loads((ROOT / "config" / "house-flashhead.json").read_text()).get("env_dir") or "")
    except (OSError, ValueError):
        return ""


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="build FlashHead's service environment from the lock")
    ap.add_argument("--dir", default="")
    ap.add_argument("--offline", action="store_true")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--sage", action="store_true", help="also SageAttention, pinned (off by default)")
    a = ap.parse_args(argv)
    d = a.dir or env_dir_from_config()
    if not d:
        print("refused: no folder given (--dir, or env_dir in config/house-flashhead.json)", file=sys.stderr)
        return 2
    env_dir = pathlib.Path(d)
    if env_dir.exists() and any(env_dir.iterdir()):
        print("refused: %s is there already and not empty (a new folder, or remove it by hand)" % env_dir, file=sys.stderr)
        return 2
    uv = shutil.which("uv")
    if not uv:
        print("refused: uv is not on this machine", file=sys.stderr)
        return 2
    why = carried_wheels_problem()
    if why not in ("", "none"):
        print("note: the kit's carried wheels are not used: %s" % why, flush=True)
    cmds = commands(env_dir, a.offline, uv, sage=a.sage)
    for c in cmds:
        print("$ " + " ".join(c), flush=True)
    if a.dry_run:
        print("dry run: nothing done")
        return 0
    for c in cmds:
        r = subprocess.run(c)
        if r.returncode != 0:
            print("FAILED: %s exited %d%s" % (c[1] + " " + c[2], r.returncode,
                                           " (offline: a package is not in uv's cache)" if a.offline else ""),
                  file=sys.stderr)
            return 1
    r = subprocess.run([str(env_dir / "bin" / "python"), "-c", CHECK_CODE], capture_output=True, text=True)
    if r.returncode != 0:
        print("FAILED: the new environment cannot import what the faster base needs:\n" + r.stderr[-800:], file=sys.stderr)
        return 1
    got = json.loads(r.stdout.strip().splitlines()[-1])
    bad = compare(got, lock_versions(LOCK.read_text()))
    if bad:
        print("FAILED: not as locked: " + "; ".join(bad), file=sys.stderr)
        return 1
    print("BUILT %s: %s; torchao squeezes (MXFP8 config imports)" % (env_dir, json.dumps(got)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
