"""The one embedding model (locks/embedding.json), fetched once and loaded offline.

The lock names the model, its revision, the two files (the ONNX graph and the tokenizer) with their sha256, the vector
size, the pooling and the two prefixes e5 wants ("query: " / "passage: "). The files live in the shared cache the lock
names (the standard hub layout, so krew's own stores find the same bytes), fetched at install through the egress switch
and checked against the lock; at run time nothing is fetched (HF_HUB_OFFLINE=1 is set for any library that might).

The runtime is onnxruntime + tokenizers on the CPU, no torch. Missing runtime, missing files, or a file whose sha does
not match: available() says why, and the index runs BM25 only.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
from pathlib import Path

from . import paths

LOCK = paths.LOCKS / "embedding.json"


def lock(path: Path | None = None) -> dict:
    return json.loads((path or LOCK).read_text(encoding="utf-8"))


def cache_dir(lk: dict | None = None, env=None) -> Path:
    """`cache_dir` from the lock with ${VAR:-default} and ~ expanded."""
    e = os.environ if env is None else env
    raw = str((lk or lock()).get("cache_dir") or "~/.local/share/crissa-models/hf")

    def sub(m):
        name, default = m.group(1), m.group(2)
        v = e.get(name)
        return v if v else (default if default is not None else "")
    raw = re.sub(r"\$\{([A-Za-z_][A-Za-z0-9_]*)(?::-([^}]*))?\}", sub, raw)
    return Path(os.path.expanduser(raw))


def snapshot_dir(lk: dict | None = None, env=None) -> Path:
    """The standard hub layout under the shared HF_HOME: <cache_dir>/hub/models--<org>--<name>/snapshots/<revision>
    (huggingface_hub's own cache is $HF_HOME/hub, so krew's snapshot_download and this fetch land in one place)."""
    lk = lk or lock()
    return cache_dir(lk, env) / "hub" / ("models--" + str(lk["repo"]).replace("/", "--")) / "snapshots" / str(lk["revision"])


def file_path(name: str, lk: dict | None = None, env=None) -> Path:
    return snapshot_dir(lk, env) / name


def sha256_of(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def present(lk: dict | None = None, env=None, *, check_sha: bool = False) -> dict:
    """{"ok", "missing": [...], "bad": [...]}: every file in place (and, when asked, its sha256 as the lock says)."""
    lk = lk or lock()
    missing, bad = [], []
    for name, want in (lk.get("files") or {}).items():
        p = file_path(name, lk, env)
        if not p.is_file():
            missing.append(name)
            continue
        if int(want.get("bytes") or 0) and p.stat().st_size != int(want["bytes"]):
            bad.append(name)
        elif check_sha and sha256_of(p) != str(want.get("sha256") or ""):
            bad.append(name)
    return {"ok": not missing and not bad, "missing": missing, "bad": bad, "dir": str(snapshot_dir(lk, env))}


def file_url(name: str, lk: dict) -> str:
    return "%s/%s/resolve/%s/%s" % (str(lk.get("hub_base") or "https://huggingface.co").rstrip("/"), lk["repo"],
                                    lk["revision"], name)


def fetch(lk: dict | None = None, *, fetch_fn=None, env=None, log=print) -> dict:
    """Fetch what is missing, check every file against the lock, and leave nothing that does not match. fetch_fn(url,
    dest) writes the bytes (the default goes through the egress switch, which refuses while kill-search is on)."""
    from ._shared import shared
    lk = lk or lock()
    if fetch_fn is None:
        E = shared("crissa_egress")
        E.refuse_install("the knowledge module's embedding model")

        def fetch_fn(url: str, dest: Path) -> None:
            with E.urlopen(url, 900.0, "the embedding model") as r, open(dest, "wb") as f:
                while True:
                    b = r.read(1 << 20)
                    if not b:
                        break
                    f.write(b)
    got = {}
    for name, want in (lk.get("files") or {}).items():
        dest = file_path(name, lk, env)
        if dest.is_file() and sha256_of(dest) == want["sha256"]:
            got[name] = "present"
            continue
        dest.parent.mkdir(parents=True, exist_ok=True)
        tmp = dest.with_suffix(dest.suffix + ".part")
        log("knowledge: fetching %s (%d MB) ..." % (name, int(want.get("bytes") or 0) // 1_000_000))
        try:
            fetch_fn(file_url(name, lk), tmp)
            if sha256_of(tmp) != want["sha256"]:
                tmp.unlink(missing_ok=True)
                got[name] = "sha256 mismatch: not kept"
                continue
            os.replace(tmp, dest)
            got[name] = "fetched"
        except Exception as e:  # noqa: BLE001
            tmp.unlink(missing_ok=True)
            got[name] = "%s: %s" % (type(e).__name__, str(e)[:160])
    return {"ok": all(v in ("present", "fetched") for v in got.values()), "files": got, "dir": str(snapshot_dir(lk, env))}


class Embedder:
    """onnxruntime + tokenizers over the lock's files. embed_query / embed_passages add the e5 prefixes; vectors are
    mean-pooled over the attention mask and L2-normalised, float32 little-endian bytes of `dim` numbers."""

    def __init__(self, lk: dict | None = None, env=None, threads: int = 2):
        import numpy as np                                    # noqa: F401  (needed below)
        import onnxruntime as ort
        from tokenizers import Tokenizer
        self.lock = lk or lock()
        self.name = "%s@%s" % (self.lock["repo"], str(self.lock["revision"])[:12])
        self.dim = int(self.lock.get("dim") or 384)
        self.max_tokens = int(self.lock.get("max_tokens") or 512)
        self.pq = str(self.lock.get("prefix_query") or "")
        self.pp = str(self.lock.get("prefix_passage") or "")
        os.environ.setdefault("HF_HUB_OFFLINE", "1")
        os.environ.setdefault("TOKENIZERS_PARALLELISM", "false")
        so = ort.SessionOptions()
        so.intra_op_num_threads = max(1, int(threads))
        so.inter_op_num_threads = 1
        self.sess = ort.InferenceSession(str(file_path("onnx/model.onnx", self.lock, env)), so,
                                         providers=["CPUExecutionProvider"])
        self.inputs = [i.name for i in self.sess.get_inputs()]
        self.tok = Tokenizer.from_file(str(file_path("onnx/tokenizer.json", self.lock, env)))
        self.tok.enable_truncation(self.max_tokens)
        self.tok.enable_padding(pad_id=self.tok.token_to_id("<pad>") or 1, pad_token="<pad>")

    def _embed(self, texts: list[str], batch: int = 16) -> list[bytes]:
        import numpy as np
        out: list[bytes] = []
        for i in range(0, len(texts), batch):
            enc = self.tok.encode_batch(texts[i:i + batch])
            ids = np.array([e.ids for e in enc], dtype="int64")
            mask = np.array([e.attention_mask for e in enc], dtype="int64")
            feed = {"input_ids": ids, "attention_mask": mask}
            if "token_type_ids" in self.inputs:
                feed["token_type_ids"] = np.zeros_like(ids)
            hidden = self.sess.run(None, feed)[0]                 # (b, t, dim)
            m = mask[..., None].astype("float32")
            pooled = (hidden * m).sum(axis=1) / np.maximum(m.sum(axis=1), 1e-9)
            norms = np.linalg.norm(pooled, axis=1, keepdims=True)
            pooled = pooled / np.maximum(norms, 1e-12)
            for row in pooled.astype("float32"):
                out.append(row.tobytes())
        return out

    def embed_passages(self, texts: list[str]) -> list[bytes]:
        return self._embed([self.pp + t for t in texts])

    def embed_query(self, q: str) -> bytes | None:
        got = self._embed([self.pq + q])
        return got[0] if got else None


def available(env=None) -> dict:
    """{"ok", "why"}: can an Embedder be made here?"""
    try:
        import onnxruntime  # noqa: F401
        import tokenizers  # noqa: F401
        import numpy  # noqa: F401
    except ImportError as e:
        return {"ok": False, "why": "no %s in this Python (the module's env has it)" % (e.name or "runtime")}
    try:
        lk = lock()
    except (OSError, ValueError) as e:
        return {"ok": False, "why": "the embedding lock does not read: %s" % e}
    pr = present(lk, env)
    if not pr["ok"]:
        return {"ok": False, "why": "model files %s: run --install" % (
            "missing " + ", ".join(pr["missing"]) if pr["missing"] else "do not match the lock: " + ", ".join(pr["bad"]))}
    return {"ok": True, "why": ""}


def make(env=None, log=None, threads: int = 2):
    """An Embedder, or None (and the reason, logged) when it cannot be made here."""
    a = available(env)
    if not a["ok"]:
        if log:
            log("knowledge: no embedder (%s); BM25 only" % a["why"])
        return None
    try:
        return Embedder(env=env, threads=threads)
    except Exception as e:  # noqa: BLE001
        if log:
            log("knowledge: the embedder did not load (%s: %s); BM25 only" % (type(e).__name__, str(e)[:160]))
        return None
