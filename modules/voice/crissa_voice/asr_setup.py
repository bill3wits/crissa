"""The voice module's ASR, installed on first use (2026-10-01).

BUILD 28: the ear is Cohere Transcribe 2.0 nano (Apache-2.0, Cohere Labs) as ONNX on the CPU, in a third party's
conversion (see COHERE_* below); a fresh install fetches only that (about 284 MB). The older ARK-ASR files are no longer
fetched anywhere; an install made before 1.0.28 keeps them and keeps hearing with them until the new files are pulled.

The older text of this file, still true of the ARK files an old install holds: ARK-ASR 0.6B, INT8 ONNX (Apache-2.0, Hugging Face Edge0/ark-asr-0.6b-int8-onnx at a pinned revision),
runs on the CPU. Its bundled runtime needs torch and transformers, so it is never part of the light
install: `python3 -m crissa_voice.asr_setup` (or the first start of scripts/crissa-asr.py with --install)
builds a private Python env and fetches the model, on the user's own machine, from PyPI, the PyTorch CPU
index and Hugging Face. About 1.7 GB of model and 1 GB of packages. Nothing is redistributed.

    <crissa home>/asr/env      the venv (python -m venv)
    <crissa home>/asr/model    the model repo at MODEL_REV, with its infer_ark_audio_onnx.py
"""
from __future__ import annotations

import json
import os
import platform
import shutil
import subprocess
import sys
import urllib.request
from pathlib import Path

from . import egress, locks, pyenv


def _home() -> Path:
    env = os.environ.get("CRISSA_HOME")
    return Path(env).expanduser() if env else Path.home() / ".crissa"


ROOT = _home() / "asr"
ENV = ROOT / "env"
MODEL = ROOT / "model"
BUILD = ROOT / "build"      # the runtime reads its LLM metadata from runtime_root/build (the house links them)
DONE = ROOT / "installed.json"
MODEL_REPO = "Edge0/ark-asr-0.6b-int8-onnx"
MODEL_REV = "ced3e6c0cc45eda7f718b885e9fd9562ed3ec94d"
# The versions the house's own ARK-ASR service runs (transformers, onnxruntime, numpy), torch from the CPU
# index (the model runs on onnxruntime; torch is only its feature extractor's dependency).
# Pinned with their sha256, and everything they pull in, in locks/asr-*.txt (locks.py); this list is the fallback
# for a machine with no lock, and what a bundle carries. librosa: the model's processor needs it.
PACKAGES = ["numpy==1.26.4", "onnxruntime==1.18.0", "transformers==4.51.3", "librosa==0.10.2"]
TORCH = ["torch==2.6.0"]
TORCH_INDEX = "https://download.pytorch.org/whl/cpu"


# ---- the new ear: Cohere Transcribe 2.0 nano, ONNX (build 28) -------------------------------------------------------
# The conversion is a third party's (hub account whisperian), made from Cohere Labs' model (Apache-2.0); its NOTICE.md
# also credits Masterx's Apache-2.0 ONNX decoder and the Hugging Face Transformers implementation. Pinned by revision
# and by the sha256 of every file: a wrong hash is deleted and reported, never used.
COHERE = ROOT / "cohere-nano"
COHERE_REPO = "whisperian/cohere-transcribe-2.0-nano-onnx"
COHERE_REV = "0f160e8363f4febc59b4d8524a12239995f25b5f"
COHERE_UPSTREAM = "CohereLabs/cohere-transcribe-2.0-nano"
COHERE_LICENCE = "Apache-2.0"
# what is fetched: path in the repo -> (bytes, sha256)
COHERE_FILES = {
    "cache_init/model.onnx": (11955, "a890b3b7f34edc7a721852155380418f3cc95c8f88204c07a4005aa8756b7888"),
    "cache_init/model.onnx.data.bsgz": (4206269, "95a43b7152f665fe9616e9fa5886bed9f3ed9b69bb99b214d4b811c4d2213cc6"),
    "config.json": (11722, "116dbc63cec3d0e1b0400ae0cc97e834b6e8367229179e69c83798c566786a4f"),
    "decoder/model.onnx": (235381, "29a52b7c228dce41c68e9ca404449d29de05280aa237fe48c3ce655a6de3a8fa"),
    "decoder/model.onnx.data.bsgz": (70880047, "eedfd7c657c4ac80c3d81348776754c6d99d62d7480e07b7f0394064800c6225"),
    "encoder/model.onnx": (524810, "b691c5c0c0c446a8fd6b44de428eff7041c0f49ca06c86ccb7fd0f9b5effaa33"),
    "encoder/model.onnx.data.bsgz": (205877976, "c1bbe19608d61f0296c2c3e54b7423e68ead2a347bef7350dd688d5f434d4ea9"),
    "frontend.f32": (133184, "9146ac7cbdcc9daa9d28e4ef7ee9959b44a6990a30e8af2698ead4ab49176f9f"),
    "tokenizer.json": (1816684, "e1d0e811976d86979b8d4320d26b52c626b45588b1d9bb39846613bdb054fee5"),
    "LICENSE": (11358, "cfc7749b96f63bd31c3c42b5c471bf756814053e847c10f3eb003417bc523d30"),
    "NOTICE.md": (1047, "04a97d8d67c65624225f57f43a505157ec20eb997070364bc628c118c76ce374"),
}
# what the kit's own unpacker writes from the packed weight files: path -> (bytes, sha256); the packed file it comes from
COHERE_UNPACKED = {
    "cache_init/model.onnx.data": (4874240, "dd3593f02f13bdce47c0c2be0ec510dc55cc22c811b76e6c7292ec7f773187ab",
                                   "cache_init/model.onnx.data.bsgz"),
    "decoder/model.onnx.data": (142659584, "71b41f9a8fc277cb8a7b84960341ade869e37b64f9707d37a914aab3163d3ae6",
                                "decoder/model.onnx.data.bsgz"),
    "encoder/model.onnx.data": (339908608, "1d7d711fcf022efc109bc9bc76b683fb4dba174cc4af4b61cfe3155ff1b0b8f1",
                                "encoder/model.onnx.data.bsgz"),
}
COHERE_STAGE = ROOT / ".cohere-staging"     # downloads and the unpacking happen here; the folder moves to COHERE whole
COHERE_DONE = ".complete"
DISK_LIMIT_PCT = 89                          # the kit's other pulls: no download while the disk is this full
DISK_MARGIN = 1 << 30
COHERE_DOWNLOAD_BYTES = sum(n for n, _ in COHERE_FILES.values())
COHERE_UNPACKED_BYTES = sum(v[0] for v in COHERE_UNPACKED.values())


def env_python() -> Path:
    return ENV / ("Scripts/python.exe" if os.name == "nt" else "bin/python")


def _sha256(path: Path) -> str:
    import hashlib
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def cohere_ready(deep: bool = False, folder: Path | None = None) -> bool:
    """Are the new ear's files all there and (deep) every one's sha256 right? The marker is written last by the pull."""
    d = Path(folder or COHERE)
    try:
        if (d / COHERE_DONE).read_text().strip() != COHERE_REV:
            return False
        for rel, (n, sha) in list(((r, (v[0], v[1])) for r, v in COHERE_UNPACKED.items())) + \
                [(r, v) for r, v in COHERE_FILES.items() if not r.endswith(".bsgz")]:
            p = d / rel
            if not p.is_file() or p.stat().st_size != n or (deep and _sha256(p) != sha):
                return False
    except OSError:
        return False
    return True


def ark_ready() -> bool:
    """The older ear's files (an install made before 1.0.28 has them; a fresh one does not)."""
    return env_python().exists() and (MODEL / "runtime_manifest.json").is_file() \
        and (MODEL / "infer_ark_audio_onnx.py").is_file()


def installed() -> bool:
    """Speech in can start: the env, and the new ear's files or the older ear's."""
    return DONE.is_file() and env_python().exists() and (cohere_ready() or ark_ready())

def _tick(value) -> bool:
    return str(value or "").strip().lower() in ("1", "true", "yes", "on")


def _disk(path: Path):
    """(percent used, bytes free) of the disk `path` is on."""
    p = Path(path)
    while not p.exists() and p != p.parent:
        p = p.parent
    u = shutil.disk_usage(p)
    return (round(100.0 * u.used / u.total) if u.total else 100), u.free


def _refuse_before_first_byte(need: int, where: Path) -> None:
    """Offline mode, kill-search, then the disk: a pull that cannot finish says so before it asks for a byte."""
    if _tick(os.environ.get("CRISSA_OFFLINE")) or _tick(os.environ.get("HF_HUB_OFFLINE")):
        raise RuntimeError("Offline mode is on, so the new ear is not fetched. Turn it off to pull it.")
    egress.refuse_install("speech in (the new ear)")
    pct, free = _disk(where)
    if pct >= DISK_LIMIT_PCT:
        raise RuntimeError("The disk is at %d%%; a download waits until it is under %d%%." % (pct, DISK_LIMIT_PCT))
    if free < need + DISK_MARGIN:
        raise RuntimeError("Not enough disk: the new ear needs %d MB free, %d MB are free."
                           % ((need + DISK_MARGIN) // 1000000, free // 1000000))


def _fetch_part(url: str, part: Path, size: int, timeout: float = 300.0) -> None:
    """One file into `part`, never past its listed size (the caller checks the hash and moves it)."""
    part.parent.mkdir(parents=True, exist_ok=True)
    got = 0
    with egress.urlopen(url, timeout, "the new ear's download") as r, open(part, "wb") as f:
        while True:
            b = r.read(1 << 20)
            if not b:
                break
            got += len(b)
            if got > size:
                raise RuntimeError("%s is larger than its listed size" % part.name)
            f.write(b)


def fetch_cohere_files(stage: Path, fetch=None, log=print, say=None) -> None:
    """Every listed file in `stage`, each checked by size and sha256. A file already there and right is kept; one that is
    wrong is deleted and the pull stops naming it. Nothing is used from a partial file."""
    fetch = fetch or _fetch_part
    for rel, (size, want) in COHERE_FILES.items():
        dest = Path(stage) / rel
        try:
            if dest.is_file() and dest.stat().st_size == size and _sha256(dest) == want:
                continue
        except OSError:
            pass
        part = dest.with_name(dest.name + ".part")
        log("asr: fetching %s (%d MB) ..." % (rel, max(1, size // 1000000)))
        try:
            fetch("https://huggingface.co/%s/resolve/%s/%s" % (COHERE_REPO, COHERE_REV, rel), part, size)
            ok = part.is_file() and part.stat().st_size == size and _sha256(part) == want
        except BaseException:
            part.unlink(missing_ok=True)
            raise
        if not ok:
            part.unlink(missing_ok=True)
            raise RuntimeError("%s from %s@%s does not match its pinned size and sha256 (not used, deleted); nothing was installed"
                               % (rel, COHERE_REPO, COHERE_REV[:8]))
        os.replace(part, dest)
        if say:
            say(rel)


def unpack_bsgz(src: Path, dst: Path, nbytes: int, want_sha: str, block: int = 1 << 20) -> None:
    """The kit's own unpacker for the model's packed weight files (byte-shuffle-gzip-v1): gzip, then per block of `block`
    bytes the four byte planes are put back together (the aligned part) and the tail follows as it is. The result is
    checked by size and sha256 and deleted when either is wrong. Needs numpy only. Nothing from the model's repo is run."""
    import gzip
    import hashlib
    import numpy as np
    src, dst = Path(src), Path(dst)
    dst.parent.mkdir(parents=True, exist_ok=True)
    h = hashlib.sha256()
    tmp = dst.with_name(dst.name + ".part")
    try:
        with gzip.open(src, "rb") as stream, open(tmp, "wb") as out:
            left = int(nbytes)
            while left:
                n = min(left, block)
                b = stream.read(n)
                if len(b) != n:
                    raise RuntimeError("Truncated packed file: %s" % src.name)
                a = n // 4 * 4
                restored = np.frombuffer(b[:a], dtype=np.uint8).reshape(4, -1).T.tobytes() + b[a:]
                out.write(restored)
                h.update(restored)
                left -= n
            if stream.read(1):
                raise RuntimeError("Oversized packed file: %s" % src.name)
        if tmp.stat().st_size != int(nbytes) or h.hexdigest() != want_sha:
            raise RuntimeError("Unpacked %s does not match its pinned size and checksum (deleted)" % dst.name)
        os.replace(tmp, dst)
    finally:
        tmp.unlink(missing_ok=True)


def finish_cohere(stage: Path, dest: Path | None = None, log=print) -> None:
    """Unpack the packed weight files in `stage`, check the whole set, then move the folder into place and write the marker
    LAST. The packed copies are not kept."""
    stage, dest = Path(stage), Path(dest or COHERE)
    for rel, (n, want, packed) in COHERE_UNPACKED.items():
        log("asr: unpacking %s ..." % rel)
        unpack_bsgz(stage / packed, stage / rel, n, want)
        (stage / packed).unlink(missing_ok=True)
    for rel, (n, want) in COHERE_FILES.items():
        if rel.endswith(".bsgz"):
            continue
        p = stage / rel
        if not p.is_file() or p.stat().st_size != n or _sha256(p) != want:
            raise RuntimeError("%s is missing or wrong after the pull; nothing was installed" % rel)
    if dest.exists():
        shutil.rmtree(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    os.replace(stage, dest)
    (dest / COHERE_DONE).write_text(COHERE_REV + "\n")


def get_cohere(fetch=None, log=print, stage: Path | None = None, dest: Path | None = None) -> None:
    """The new ear in place and verified: ~284 MB download, ~470 MB unpacked, into <home>/asr/cohere-nano/. Does nothing when
    it is already complete and every file's sha256 is right."""
    dest, stage = Path(dest or COHERE), Path(stage or COHERE_STAGE)
    if cohere_ready(deep=True, folder=dest):
        return
    _refuse_before_first_byte(COHERE_DOWNLOAD_BYTES + COHERE_UNPACKED_BYTES, dest)
    fetch_cohere_files(stage, fetch, log)
    finish_cohere(stage, dest, log)


def ear_offer() -> dict:
    """What Setup and the Control Panel show for an install made before 1.0.28 that still hears with the older files:
    one line and a key. Never offered on a fresh machine (Setup pulls the new ear itself) or once the new files are there.
    Nothing is downloaded without a press."""
    if cohere_ready() or not ark_ready():
        return {"available": False, "line": ""}
    mb = int(round(COHERE_DOWNLOAD_BYTES / 1e6))
    return {"available": True, "mb": mb, "repo": COHERE_REPO, "licence": COHERE_LICENCE,
            "line": "A faster ear is available (%d MB). Pull" % mb}



def _fetch(url: str, dest: Path, timeout: float = 300.0) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_name(dest.name + ".part")
    with egress.urlopen(url, timeout, "the speech-in model download") as r, open(tmp, "wb") as f:
        shutil.copyfileobj(r, f, 1 << 20)
    os.replace(tmp, dest)


def _run(cmd: list[str]) -> None:
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError("%s failed: %s" % (" ".join(cmd[:4]), (r.stderr or r.stdout)[-400:]))


def make_env(run=_run, log=print) -> str:
    """Build the venv once; the package step always runs (pip skips what is already there), so an env
    from an older pin list is repaired rather than trusted. From the hash lock for this machine
    (locks/asr-<target>-py<v>.txt, --require-hashes --no-deps) when there is one, else by the exact pins below,
    said on screen. Returns how it installed."""
    log("asr: " + pyenv.make(ENV, run, log))
    torch = (["--index-url", TORCH_INDEX] if sys.platform.startswith("linux") else []) + TORCH   # the CPU build
    return locks.pip_install(env_python(), "asr", run, log, version=pyenv.target_version(), fallback=[torch, PACKAGES])


def in_env() -> bool:
    """Is this interpreter the ASR env's? A venv's python is a symlink to its base, so compare prefixes."""
    try:
        return Path(sys.prefix).resolve() == ENV.resolve()
    except OSError:
        return False


def place_build() -> None:
    """The runtime's build/ is two metadata files that ship at the model's top level."""
    BUILD.mkdir(parents=True, exist_ok=True)
    for f in MODEL.glob("llm_kv_*.json"):
        shutil.copy2(f, BUILD / f.name)


def get_model(fetch=_fetch, dest: Path | None = None, scratch: Path | None = None) -> None:
    dest, scratch = dest or MODEL, scratch or ROOT
    if (dest / ".complete").is_file():
        if dest == MODEL:
            place_build()
        return
    scratch.mkdir(parents=True, exist_ok=True)
    listing = scratch / "model-tree.json"
    fetch("https://huggingface.co/api/models/%s/tree/%s?recursive=1" % (MODEL_REPO, MODEL_REV), listing)
    files = [e["path"] for e in json.loads(listing.read_text()) if e.get("type") == "file"]
    if "runtime_manifest.json" not in files or "infer_ark_audio_onnx.py" not in files:
        raise RuntimeError("the model listing is missing its runtime files")
    for rel in files:
        fetch("https://huggingface.co/%s/resolve/%s/%s" % (MODEL_REPO, MODEL_REV, rel), dest / rel)
    if dest == MODEL:
        place_build()
    (dest / ".complete").write_text(MODEL_REV + "\n")
    listing.unlink()


# ---- the offline bundle (crissa_bundle; the User 2026-10-05) -------------------------------------------------
# Made on a connected machine like this one, with the same Python minor version (the wheels are tied to it):
# every wheel the env needs and the model. Installed with pip --no-index from the bundle alone.

def _bundle_mod():
    try:
        from . import crissa_bundle as B          # the copy the pack puts beside this file
    except ImportError:
        sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "lib"))
        import crissa_bundle as B                 # noqa: E402
    return B


def build_bundle(out_dir: Path, run=_run, fetch=_fetch, log=print) -> Path:
    import tempfile
    B = _bundle_mod()
    why = unsupported()
    if why:
        raise RuntimeError(why)
    egress.refuse_install("making the speech-in bundle")
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    work = Path(tempfile.mkdtemp(prefix="asr-bundle-", dir=out_dir))
    try:
        folder = work / "asr"
        wheels = folder / "wheels"
        wheels.mkdir(parents=True)
        log("asr bundle: the wheels …")
        dl = [sys.executable, "-m", "pip", "download", "--quiet", "--disable-pip-version-check", "--only-binary=:all:",
              "--dest", str(wheels)]
        run(dl + (["--index-url", TORCH_INDEX] if sys.platform.startswith("linux") else []) + TORCH)
        run(dl + PACKAGES)
        log("asr bundle: the new ear (packed, each file checked) ...")
        fetch_cohere_files(folder / "cohere", fetch if fetch is not _fetch else None, log)
        tar = B.write(folder, "asr", pins={"model": COHERE_REPO, "model_rev": COHERE_REV, "packages": PACKAGES + TORCH},
                      python=B.python_tag(), out=out_dir / ("asr-%s-py%s%s" % (B.platform_tag(), B.python_tag(), B.SUFFIX)))
        log("asr bundle: %s" % tar)
        return tar
    finally:
        shutil.rmtree(work, ignore_errors=True)


def install_bundle(path: Path, run=_run, log=print) -> dict:
    """Install from a bundle with no network. Refused before anything is written when the bundle is not this
    machine's, or not this Python's."""
    B = _bundle_mod()
    why = unsupported()
    if why:
        raise RuntimeError(why)
    folder, man = B.open_bundle(Path(path), "asr", python=B.python_tag())
    try:
        if (man.get("pins") or {}).get("model_rev") != COHERE_REV:
            raise B.BundleRefused("the bundle's model is not the one this module expects")
        ROOT.mkdir(parents=True, exist_ok=True)
        if not env_python().exists():
            run([sys.executable, "-m", "venv", str(ENV)])
        log("asr: installing the env from the bundle (offline) …")
        run([str(env_python()), "-m", "pip", "install", "--quiet", "--disable-pip-version-check", "--no-index",
             "--find-links", str(folder / "wheels")] + TORCH + PACKAGES)
        B.copy_tree(folder / "cohere", COHERE_STAGE)
        finish_cohere(COHERE_STAGE, COHERE, log)
        rec = {"model": COHERE_REPO, "rev": COHERE_REV, "packages": PACKAGES + TORCH, "from": "bundle",
               "built_at": man.get("built_at")}
        DONE.write_text(json.dumps(rec) + "\n")
        log("asr: installed from the bundle")
        return rec
    finally:
        if not Path(path).is_dir():
            shutil.rmtree(folder, ignore_errors=True)


def python_advice(plat: str | None = None) -> str:
    """What to do about a wrong Python (2026-10-07): the env makes its own (pyenv.py); only its switch being off
    leaves the running Python in charge."""
    return pyenv.ADVICE


def unsupported(version=None, plat: str | None = None, machine: str | None = None) -> str:
    """'' when this Python can build the env, else why not, said before anything downloads (2026-10-04).
    The pins have wheels for CPython 3.9-3.12 only, and torch has no Intel Mac build after 2.2 (an Apple
    Silicon Mac running an Intel Python under Rosetta reads as Intel too). Kill CRISSA_ASR_ANY_PYTHON=1."""
    if os.environ.get("CRISSA_ASR_ANY_PYTHON", "").strip() == "1":
        return ""
    v = tuple(version or pyenv.target_version())
    p = plat or sys.platform
    m = (machine or platform.machine()).lower()
    if not ((3, 9) <= v <= (3, 12)):
        return ("speech-to-text needs Python 3.9 to 3.12 (this is %d.%d): its pinned numpy and onnxruntime "
                "have no wheels for it. " % v) + python_advice(p)
    if p == "darwin" and m in ("x86_64", "i386"):
        return ("speech-to-text needs an Apple Silicon Mac: torch 2.6 has no Intel Mac build. "
                "On Apple Silicon, run the installer with an arm64 Python, not an Intel one under Rosetta.")
    return ""


def install(log=print) -> dict:
    """A fresh install: the env, then the new ear only (about 284 MB). The older ARK files are not fetched."""
    why = unsupported()
    if why:
        raise RuntimeError(why)
    egress.refuse_install("speech in (the ASR)")
    ROOT.mkdir(parents=True, exist_ok=True)
    log("asr: building the Python env (onnxruntime, numpy, tokenizers) ...")
    how = make_env(log=log)
    log("asr: fetching %s @ %s ..." % (COHERE_REPO, COHERE_REV[:8]))
    get_cohere(log=log)
    rec = {"model": COHERE_REPO, "rev": COHERE_REV, "licence": COHERE_LICENCE, "upstream": COHERE_UPSTREAM,
           "packages": PACKAGES + TORCH, "installed_by": how}
    DONE.write_text(json.dumps(rec) + "\n")
    log("asr: installed in %s" % ROOT)
    return rec


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser(description="speech in: install online, or make / install an offline bundle")
    ap.add_argument("--bundle-build", metavar="DIR", help="make an offline bundle in DIR (on a connected machine)")
    ap.add_argument("--bundle-install", metavar="FILE", help="install from a bundle, no network")
    ap.add_argument("--pull-ear", action="store_true", help="fetch and check the new ear's files (about 284 MB)")
    a = ap.parse_args()
    if a.pull_ear:
        get_cohere()
    elif a.bundle_build:
        build_bundle(Path(a.bundle_build))
    elif a.bundle_install:
        install_bundle(Path(a.bundle_install))
    else:
        install()
