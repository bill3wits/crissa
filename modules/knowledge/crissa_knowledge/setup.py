"""Install (scripts/crissa-knowledge.py --install): the module's own Python env from a hash lock and the embedding
model from its lock, both once.

    <state home>/knowledge/env           a venv from locks/knowledge-<target>-py312.txt (pip --require-hashes --no-deps)
    <shared cache>/models--.../snapshots/<rev>/onnx/{model.onnx,tokenizer.json}   the model (embed.py: sha256 checked)
    <state home>/knowledge/install.json  the record

A machine with no lock for its platform or Python installs the same packages by the version pins in locks/knowledge.in
and says so. Every download goes through the egress switch (lib/crissa_egress), so kill-search refuses it.
"""
from __future__ import annotations

import json
import os
import platform
import subprocess
import sys
import time
from pathlib import Path

from . import embed, paths
from ._shared import shared

PYPI = "https://pypi.org/simple"
IN_ENV_FLAG = "CRISSA_KNOWLEDGE_IN_ENV"


def env_python(env_dir: Path | None = None) -> Path:
    return (env_dir or paths.env_dir()) / ("Scripts/python.exe" if os.name == "nt" else "bin/python")


def installed() -> bool:
    return paths.install_record().is_file()


def in_env() -> bool:
    try:
        return Path(sys.prefix).resolve() == paths.env_dir().resolve()
    except OSError:
        return False


def target(plat: str | None = None, machine: str | None = None) -> str:
    p = plat or sys.platform
    m = (machine or platform.machine() or "").lower()
    if p == "darwin":
        return "macos-arm64" if m in ("arm64", "aarch64") else "macos-" + (m or "unknown")
    if p.startswith("linux"):
        arch = "aarch64" if m in ("aarch64", "arm64") else ("x86_64" if m in ("x86_64", "amd64") else (m or "unknown"))
        return "linux-%s-cpu" % arch
    return p


def lock_path(plat: str | None = None, machine: str | None = None, version=None) -> Path | None:
    v = version or sys.version_info[:2]
    p = paths.LOCKS / ("knowledge-%s-py%d%d.txt" % (target(plat, machine), v[0], v[1]))
    return p if p.is_file() else None


def pins() -> list[str]:
    out = []
    for ln in (paths.LOCKS / "knowledge.in").read_text(encoding="utf-8").splitlines():
        s = ln.split("#", 1)[0].strip()
        if s:
            out.append(s)
    return out


def unsupported() -> str:
    if sys.version_info < (3, 10):
        return "Python %d.%d is too old (3.10 or newer)" % sys.version_info[:2]
    return ""


def _run(cmd: list[str]) -> None:
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError("%s failed: %s" % (" ".join(cmd[:4]), (r.stderr or r.stdout)[-400:]))


def make_env(run=_run, log=print) -> str:
    shared("crissa_egress").refuse_install("the knowledge module's Python packages")
    env_dir = paths.env_dir()
    if not env_python(env_dir).exists():
        log("knowledge: making the env at %s ..." % env_dir)
        env_dir.parent.mkdir(parents=True, exist_ok=True)
        run([sys.executable, "-m", "venv", str(env_dir)])
    py = str(env_python(env_dir))
    pip = [py, "-m", "pip", "install", "--quiet", "--disable-pip-version-check"]
    v = sys.version_info[:2]
    lp = lock_path(version=v)
    if lp is not None:
        log("knowledge: installing %s (hash lock) ..." % lp.name)
        run(pip + ["--require-hashes", "--no-deps", "--index-url", PYPI, "-r", str(lp)])
        return "lock:" + lp.name
    why = "no hash lock for %s on Python %d.%d" % (target(), v[0], v[1])
    log("knowledge: %s; installing by the version pins without a hash check (Python 3.12 has locks)" % why)
    run(pip + pins())
    return "pins (%s)" % why


def install(log=print, *, env: bool = True, model: bool = True, fetch_fn=None) -> dict:
    why = unsupported()
    rec: dict
    if why:
        rec = {"ok": False, "why": why, "at": time.strftime("%Y-%m-%dT%H:%M:%S")}
    else:
        how = make_env(log=log) if env else "skipped"
        got = embed.fetch(log=log, fetch_fn=fetch_fn) if model else {"ok": False, "files": {}, "skipped": True}
        rec = {"ok": True, "env": how, "python": str(env_python()), "model": got, "lock": embed.LOCK.name,
               "at": time.strftime("%Y-%m-%dT%H:%M:%S")}
        if not got.get("ok"):
            log("knowledge: the embedding model is not complete (%s); the index runs on keywords until it is"
                % json.dumps(got.get("files")))
    paths.root().mkdir(parents=True, exist_ok=True)
    paths.install_record().write_text(json.dumps(rec, indent=1) + "\n", encoding="utf-8")
    log("knowledge: installed (%s)" % (rec.get("env") if rec.get("ok") else rec.get("why")))
    return rec


def status() -> dict:
    try:
        rec = json.loads(paths.install_record().read_text(encoding="utf-8")) if installed() else {}
    except ValueError:
        rec = {}
    return {"installed": installed(), "env": str(paths.env_dir()), "record": rec,
            "lock": (lock_path() or Path("")).name or None, "model": embed.present() if embed.LOCK.is_file() else {}}


def reexec_in_env(argv: list[str]) -> None:
    """Run `argv` under the module env's Python when this process is not already in it (the service, the builds)."""
    py = env_python()
    if py.exists() and not in_env() and not os.environ.get(IN_ENV_FLAG):
        os.environ[IN_ENV_FLAG] = "1"
        os.execv(str(py), [str(py)] + argv)
