"""The index: krew's docs index design, byte for byte where it counts (plugins/krew-docs/docs_index.py).

Hybrid on purpose. BM25 (SQLite FTS5) wins on exact nouns: switch names, file paths, ids. Vectors win on the question
nobody phrased the same way twice. Both run and the ranks are fused (reciprocal rank, k=60). Same tables (docs, chunks,
chunks_fts, vecs, meta), same chunking (markdown headings are the seam, 1200 chars with a 150 overlap), same query
shape, so an index krew built is read here as one more database (query(extra=...)) and krew reads ours.

Without an embedder the index still builds and answers, BM25 only, and status() says so.
"""
from __future__ import annotations

import hashlib
import os
import re
import sqlite3
import time
from pathlib import Path
from typing import Iterable

DIM = 384
CHUNK = 1200          # chars; a heading's prose, not a paragraph and not a file
# OVERLAP is why the chunk loop stops at the tail: once fewer than OVERLAP chars remain the stride would clamp to 1
# and emit a near-duplicate chunk per character.
OVERLAP = 150
MAX_FILE = 2_000_000  # bytes; a larger file is skipped and counted as `too_big`
K_RRF = 60
KIT_BOOST = 1.6
_VERSION_Q = re.compile(r"\b(this version|this release|what'?s new|what is new|new in|changelog|change log|release notes)\b",
                        re.I)
TOP = 60
# build 29 part K: a pack's REFERENCE LIBRARY (third-party documentation about a tool, not about her) is ranked as a tier
# of its own, so a big one cannot push her own answers out. CRISSA_KNOWLEDGE_REFERENCE_TIER=0 = the old single ranking.
REFERENCE_ENV = "CRISSA_KNOWLEDGE_REFERENCE_TIER"
REFERENCE_SOURCE = "reference"   # &source=reference asks the reference tier alone
MODELS_SOURCE = "models"         # external model READMEs: always untrusted reference tier
MODELS_SCORE_FACTOR = 0.65       # down-weight in non-tiered keyword/hybrid fallback so kit always leads
REF_POOL = 300        # candidates read from the keyword ranking before the tiers are split
REF_HANDICAP = 0.0225  # a reference page must be this much closer (cosine) to the question than one of her own to rank above it
REF_ADDRESSED = 0.03  # ...and this much more when the question speaks to her (you, your, her name): it is about her
_ADDRESSED = re.compile(r"\b(you|your|yours|yourself|crissa)\b", re.I)

SCHEMA = """
CREATE TABLE IF NOT EXISTS docs(
  id INTEGER PRIMARY KEY, source TEXT NOT NULL, ref TEXT NOT NULL UNIQUE,
  title TEXT, mtime REAL, sha TEXT, nchunks INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS chunks(
  id INTEGER PRIMARY KEY, doc_id INTEGER NOT NULL, ord INTEGER, heading TEXT, text TEXT);
CREATE INDEX IF NOT EXISTS chunks_doc ON chunks(doc_id);
CREATE VIRTUAL TABLE IF NOT EXISTS chunks_fts USING fts5(
  text, heading, content='chunks', content_rowid='id', tokenize='porter unicode61');
CREATE TABLE IF NOT EXISTS vecs(chunk_id INTEGER PRIMARY KEY, v BLOB NOT NULL);
CREATE TABLE IF NOT EXISTS meta(k TEXT PRIMARY KEY, v TEXT);
"""


def connect(path: Path, create: bool = True) -> sqlite3.Connection:
    path = Path(path)
    if create:
        path.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(str(path) if create else "file:%s?mode=ro" % path, uri=not create)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA busy_timeout = 30000")        # a reader waits for a running build instead of failing
    if create:
        con.executescript(SCHEMA)
    return con


def chunk_text(text: str) -> list[tuple[str, str]]:
    """(heading, body) pieces. Markdown headings are the seam; a long section is packed with overlap so a sentence is
    never cut between two chunks that both then miss it."""
    text = text.replace("\r\n", "\n")
    parts: list[tuple[str, str]] = []
    cur_head, buf = "", []
    for ln in text.split("\n"):
        m = re.match(r"^(#{1,4})\s+(.*)$", ln)
        if m:
            if buf:
                parts.append((cur_head, "\n".join(buf).strip()))
                buf = []
            cur_head = m.group(2).strip()
            continue
        buf.append(ln)
    if buf:
        parts.append((cur_head, "\n".join(buf).strip()))
    out: list[tuple[str, str]] = []
    for head, body in parts:
        if not body:
            continue
        if len(body) <= CHUNK:
            out.append((head, body))
            continue
        i = 0
        while i < len(body):
            piece = body[i:i + CHUNK]
            if len(piece) == CHUNK:
                cut = max(piece.rfind("\n\n"), piece.rfind(". "), piece.rfind("\n"))
                if cut > CHUNK // 2:
                    piece = piece[:cut + 1]
            out.append((head, piece.strip()))
            if i + len(piece) >= len(body):
                break
            i += max(1, len(piece) - OVERLAP)
    return [(h, b) for h, b in out if len(b) > 40]


def reference_on(env=None) -> bool:
    e = os.environ if env is None else env
    v = e.get(REFERENCE_ENV)
    return str("1" if v is None else v).strip().lower() not in ("0", "off", "false", "no")


def fts_query(q: str) -> str:
    """Each token quoted: a bare hyphenated id is FTS5 syntax ("no such column"); a quoted token is a phrase."""
    toks = re.findall(r"[A-Za-z0-9_][A-Za-z0-9_.-]{2,}", q)
    return " OR ".join('"' + t.replace('"', "") + '"' for t in toks) or ('"' + q.replace('"', "") + '"')


class Index:
    """One database and, optionally, one embedder (embed.Embedder: embed_passages(list[str]) -> list[bytes],
    embed_query(str) -> bytes | None, .name)."""

    def __init__(self, path: Path, embedder=None):
        self.path = Path(path)
        self.embedder = embedder
        self.con = connect(self.path)

    def close(self) -> None:
        try:
            self.con.close()
        except sqlite3.Error:
            pass

    # ---- build ------------------------------------------------------------------------------------------------------
    def _drop_chunks(self, doc_id: int) -> None:
        ids = [r[0] for r in self.con.execute("SELECT id FROM chunks WHERE doc_id = ?", (doc_id,))]
        if ids:
            qs = ",".join("?" * len(ids))
            self.con.execute("DELETE FROM chunks_fts WHERE rowid IN (%s)" % qs, ids)
            self.con.execute("DELETE FROM vecs WHERE chunk_id IN (%s)" % qs, ids)
            self.con.execute("DELETE FROM chunks WHERE doc_id = ?", (doc_id,))

    def upsert(self, source: str, docs: Iterable[dict], *, full: bool = False, stats: dict | None = None,
               embed: bool = True) -> dict:
        """docs: {"ref", "title", "mtime", "text"}. Unchanged text (by sha1) is skipped unless full. Refs this pass did
        not yield are pruned from `source`: an index that outlives its corpus is confidently wrong."""
        st = stats if stats is not None else {}
        for k in ("seen", "new", "updated", "skipped", "chunks", "embedded", "pruned", "too_big"):
            st.setdefault(k, 0)
        live: set[str] = set()
        for doc in docs:
            ref = str(doc["ref"])
            live.add(ref)
            st["seen"] += 1
            text = str(doc.get("text") or "")
            if len(text.encode("utf-8", "replace")) > MAX_FILE:
                st["too_big"] += 1
                continue
            sha = hashlib.sha1(text.encode("utf-8", "replace")).hexdigest()
            row = self.con.execute("SELECT id, sha FROM docs WHERE ref = ?", (ref,)).fetchone()
            if row and row["sha"] == sha and not full:
                st["skipped"] += 1
                continue
            pieces = chunk_text(text)
            if not pieces:
                st["skipped"] += 1
                continue
            with self.con:
                if row:
                    self._drop_chunks(row["id"])
                    self.con.execute("UPDATE docs SET source=?, title=?, mtime=?, sha=?, nchunks=? WHERE id=?",
                                     (source, doc.get("title"), doc.get("mtime"), sha, len(pieces), row["id"]))
                    doc_id = row["id"]
                    st["updated"] += 1
                else:
                    cur = self.con.execute("INSERT INTO docs(source, ref, title, mtime, sha, nchunks) VALUES (?,?,?,?,?,?)",
                                           (source, ref, doc.get("title"), doc.get("mtime"), sha, len(pieces)))
                    doc_id = cur.lastrowid
                    st["new"] += 1
                cids = []
                for i, (head, body) in enumerate(pieces):
                    cur = self.con.execute("INSERT INTO chunks(doc_id, ord, heading, text) VALUES (?,?,?,?)",
                                           (doc_id, i, head, body))
                    cids.append(cur.lastrowid)
                    self.con.execute("INSERT INTO chunks_fts(rowid, text, heading) VALUES (?,?,?)",
                                     (cur.lastrowid, body, head))
                st["chunks"] += len(pieces)
                if embed and self.embedder is not None:
                    vecs = self.embedder.embed_passages([("%s\n%s" % (h, b)) if h else b for h, b in pieces])
                    if vecs:
                        self.con.executemany("INSERT OR REPLACE INTO vecs(chunk_id, v) VALUES (?,?)",
                                             list(zip(cids, vecs)))
                        st["embedded"] += len(vecs)
        st["pruned"] += self.prune(source, live)
        with self.con:
            self.con.execute("INSERT OR REPLACE INTO meta(k, v) VALUES ('built_at', ?)", (str(time.time()),))
            self.con.execute("INSERT OR REPLACE INTO meta(k, v) VALUES ('model', ?)",
                             (self.embedder.name if self.embedder is not None else "none (BM25 only)",))
        return st

    def prune(self, source: str, live: set[str]) -> int:
        gone = [r["id"] for r in self.con.execute("SELECT id, ref FROM docs WHERE source = ?", (source,))
                if r["ref"] not in live]
        with self.con:
            for doc_id in gone:
                self._drop_chunks(doc_id)
                self.con.execute("DELETE FROM docs WHERE id = ?", (doc_id,))
        return len(gone)

    def drop_source(self, source: str) -> int:
        return self.prune(source, set())

    # ---- query ------------------------------------------------------------------------------------------------------
    @staticmethod
    def _rank(con: sqlite3.Connection, q: str, qv: bytes | None, vectors_ok: bool) -> tuple[dict, dict]:
        ranks: dict[int, float] = {}
        why: dict[int, list[str]] = {}
        try:
            rows = con.execute("SELECT rowid FROM chunks_fts WHERE chunks_fts MATCH ? ORDER BY bm25(chunks_fts) LIMIT ?",
                               (fts_query(q), TOP)).fetchall()
        except sqlite3.OperationalError:
            rows = []
        for i, r in enumerate(rows):
            ranks[r[0]] = ranks.get(r[0], 0.0) + 1.0 / (K_RRF + i + 1)
            why.setdefault(r[0], []).append("bm25")
        if qv is not None and vectors_ok:
            try:
                import numpy as np
                vrows = con.execute("SELECT chunk_id, v FROM vecs").fetchall()
            except (ImportError, sqlite3.Error):
                vrows = []
            if vrows:
                ids = np.array([r[0] for r in vrows])
                mat = np.frombuffer(b"".join(bytes(r[1]) for r in vrows), dtype="float32").reshape(len(ids), -1)
                qa = np.frombuffer(qv, dtype="float32")
                if mat.shape[1] == qa.shape[0]:
                    sims = mat @ qa
                    for i, j in enumerate(np.argsort(-sims)[:TOP]):
                        cid = int(ids[j])
                        ranks[cid] = ranks.get(cid, 0.0) + 1.0 / (K_RRF + i + 1)
                        why.setdefault(cid, []).append("vec %.2f" % float(sims[j]))
        return ranks, why

    @staticmethod
    def _rows(con: sqlite3.Connection, ranks: dict, why: dict, label: str, source: str | None, n: int) -> list[dict]:
        out = []
        for cid in sorted(ranks, key=lambda c: -ranks[c]):
            row = con.execute("SELECT c.text, c.heading, c.ord, d.source, d.ref, d.title, d.nchunks FROM chunks c "
                              "JOIN docs d ON d.id = c.doc_id WHERE c.id = ?", (cid,)).fetchone()
            if not row:
                continue
            src = (label + ":" + row["source"]) if label else row["source"]
            if source and src != source and row["source"] != source:
                continue
            out.append({"score": round(ranks[cid], 5), "why": ",".join(why.get(cid, [])), "source": src,
                        "ref": row["ref"], "title": row["title"], "heading": row["heading"], "part": row["ord"],
                        "parts": row["nchunks"], "text": row["text"]})
            if len(out) >= n:
                break
        return out

    # ---- the reference tier (build 29 part K) ------------------------------------------------------------------------
    @staticmethod
    def _ref_ids(con: sqlite3.Connection, prefixes: list, include_models: bool = True) -> set:
        ids: set = set()
        for pre in prefixes:
            like = str(pre).replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
            ids.update(r[0] for r in con.execute("SELECT c.id FROM chunks c JOIN docs d ON d.id = c.doc_id "
                                                 "WHERE d.title LIKE ? ESCAPE '\\'", (like,)))
        if include_models:
            ids.update(r[0] for r in con.execute("SELECT c.id FROM chunks c JOIN docs d ON d.id = c.doc_id "
                                                 "WHERE d.source = ?", (MODELS_SOURCE,)))
        return ids

    @staticmethod
    def _has_models(con: sqlite3.Connection) -> bool:
        try:
            row = con.execute("SELECT 1 FROM docs WHERE source = ? LIMIT 1", (MODELS_SOURCE,)).fetchone()
            return row is not None
        except sqlite3.Error:
            return False

    @staticmethod
    def _pools(con: sqlite3.Connection, q: str, qv: bytes | None, vectors_ok: bool):
        """The keyword ranking (REF_POOL deep) and every vector's cosine, ready to be split by tier."""
        try:
            rows = con.execute("SELECT rowid FROM chunks_fts WHERE chunks_fts MATCH ? ORDER BY bm25(chunks_fts) LIMIT ?",
                               (fts_query(q), REF_POOL)).fetchall()
        except sqlite3.OperationalError:
            rows = []
        bm = [r[0] for r in rows]
        vec = None
        if qv is not None and vectors_ok:
            try:
                import numpy as np
                vrows = con.execute("SELECT chunk_id, v FROM vecs").fetchall()
            except (ImportError, sqlite3.Error):
                vrows = []
            if vrows:
                ids = np.array([r[0] for r in vrows])
                mat = np.frombuffer(b"".join(bytes(r[1]) for r in vrows), dtype="float32").reshape(len(ids), -1)
                qa = np.frombuffer(qv, dtype="float32")
                if mat.shape[1] == qa.shape[0]:
                    vec = (ids, mat @ qa)
        return bm, vec

    @staticmethod
    def _tier_rank(bm: list, vec, member) -> tuple[dict, dict, dict]:
        """One tier's own reciprocal-rank fusion over the chunks `member(chunk_id)` says belong to it, and the cosine of
        every one of its chunks (so the big tier cannot crowd the other tier's candidates out of a shared top 60)."""
        ranks: dict = {}
        why: dict = {}
        cos: dict = {}
        for i, cid in enumerate([c for c in bm if member(c)][:TOP]):
            ranks[cid] = ranks.get(cid, 0.0) + 1.0 / (K_RRF + i + 1)
            why.setdefault(cid, []).append("bm25")
        if vec is not None:
            import numpy as np
            ids, sims = vec
            keep = np.array([member(int(c)) for c in ids], dtype=bool)
            if keep.any():
                kid, ks = ids[keep], sims[keep]
                cos = {int(c): float(x) for c, x in zip(kid, ks)}
                for i, j in enumerate(np.argsort(-ks)[:TOP]):
                    cid = int(kid[j])
                    ranks[cid] = ranks.get(cid, 0.0) + 1.0 / (K_RRF + i + 1)
                    why.setdefault(cid, []).append("vec %.2f" % float(ks[j]))
        return ranks, why, cos

    @staticmethod
    def _tier_rows(con, ranks: dict, why: dict, cos: dict, label: str, source: str | None, n: int, tier: str) -> list[dict]:
        out = []
        for cid in sorted(ranks, key=lambda c: -ranks[c]):
            row = con.execute("SELECT c.text, c.heading, c.ord, d.source, d.ref, d.title, d.nchunks FROM chunks c "
                              "JOIN docs d ON d.id = c.doc_id WHERE c.id = ?", (cid,)).fetchone()
            if not row:
                continue
            src = (label + ":" + row["source"]) if label else row["source"]
            if source and src != source and row["source"] != source:
                continue
            out.append({"score": round(ranks[cid], 5), "why": ",".join(why.get(cid, [])), "source": src,
                        "ref": row["ref"], "title": row["title"], "heading": row["heading"], "part": row["ord"],
                        "parts": row["nchunks"], "text": row["text"], "tier": tier, "cos": cos.get(cid)})
            if len(out) >= n:
                break
        return out

    def _query_tiered(self, q: str, n: int, source: str | None, extra: list, reference: dict, qv) -> list[dict]:
        """Her own tier (kit, release, memory, files, camera, a pack's own pages) and the reference tier are each ranked
        among themselves, then their candidates are ordered by how close each is to the question (cosine), a reference
        page counting REF_HANDICAP less: it leads only where it is clearly the better answer. Without vectors her tier is
        listed first and the reference tier fills what is left. source=reference asks the reference tier alone."""
        prefixes = [str(p) for p in (reference.get("prefixes") or [])]
        labels = set(str(x) for x in (reference.get("labels") or []))
        ref_only = source == REFERENCE_SOURCE
        hits: list = []
        dbs = [("", self.con, True)]
        opened = []
        for label, path, vok in extra or []:
            try:
                dbs.append((label, connect(Path(path), create=False), bool(vok)))
                opened.append(dbs[-1][1])
            except sqlite3.Error:
                continue
        try:
            for label, con, vok in dbs:
                try:
                    ids = None if label else self._ref_ids(con, prefixes, include_models=True)
                    bm, vec = self._pools(con, q, qv, vok)
                    for tier_is_ref in (False, True):
                        if label:
                            if tier_is_ref != (label in labels):
                                continue
                            member = lambda c: True  # noqa: E731
                        elif tier_is_ref:
                            member = lambda c, ids=ids: c in ids  # noqa: E731
                        else:
                            member = lambda c, ids=ids: c not in ids  # noqa: E731
                        ranks, why, cos = self._tier_rank(bm, vec, member)
                        hits += self._tier_rows(con, ranks, why, cos, label, None if ref_only else source, n * 3,
                                                "reference" if tier_is_ref else "own")
                except sqlite3.Error:
                    continue
        finally:
            for c in opened:
                c.close()
        if ref_only:
            hits = [h for h in hits if h["tier"] == "reference"]
        if _VERSION_Q.search(q or "") and os.environ.get("CRISSA_KNOWLEDGE_KIT_FIRST", "1") != "0":
            for h in hits:
                if h["source"] == "kit":
                    h["score"] = round(h["score"] * KIT_BOOST, 5)
        def key(h):
            if h["cos"] is None:                       # keywords only: her tier first, then the reference tier, by fused rank
                return (1 if h["tier"] == "reference" else 0, -h["score"])
            c = h["cos"] - ((REF_HANDICAP + (REF_ADDRESSED if _ADDRESSED.search(q or "") else 0.0))
                            if h["tier"] == "reference" else 0.0)
            if h["source"] == "kit" and _VERSION_Q.search(q or "") and os.environ.get("CRISSA_KNOWLEDGE_KIT_FIRST", "1") != "0":
                c += 0.05
            return (0, -c)
        hits.sort(key=key)
        return hits[:n]

    def query(self, q: str, n: int = 8, *, source: str | None = None, extra: list | None = None,
              reference: dict | None = None) -> list[dict]:
        """BM25 and cosine, fused by reciprocal rank. `extra` = [(label, db_path, vectors_ok)]: other indexes of the
        same schema (krew's) ranked the same way, their hits labelled "<label>:<source>"; vectors are compared only
        where the other index says it used our model (vectors_ok)."""
        qv = self.embedder.embed_query(q) if self.embedder is not None else None
        ref_on = reference_on()
        has_ref_marks = bool(reference and (reference.get("prefixes") or reference.get("labels")))
        if ref_on and (has_ref_marks or (source != MODELS_SOURCE and self._has_models(self.con))):
            return self._query_tiered(q, n, source, extra or [], reference or {}, qv)
        ranks, why = self._rank(self.con, q, qv, True)
        out = self._rows(self.con, ranks, why, "", source, n * 3)
        for label, path, vectors_ok in extra or []:
            try:
                con = connect(Path(path), create=False)
            except sqlite3.Error:
                continue
            try:
                r2, w2 = self._rank(con, q, qv, bool(vectors_ok))
                out += self._rows(con, r2, w2, label, source, n * 3)
            except sqlite3.Error:
                pass
            finally:
                con.close()
        if source != MODELS_SOURCE:
            for h in out:
                if h["source"] == MODELS_SOURCE or h["source"].endswith(":" + MODELS_SOURCE):
                    h["score"] = round(h["score"] * MODELS_SCORE_FACTOR, 5)
        if _VERSION_Q.search(q or "") and os.environ.get("CRISSA_KNOWLEDGE_KIT_FIRST", "1") != "0":
            # 12-04: 'what is new in this version' means THIS install's kit, not another repo's changelog
            for h in out:
                if h["source"] == "kit":
                    h["score"] = round(h["score"] * KIT_BOOST, 5)
        out.sort(key=lambda h: -h["score"])
        return out[:n]

    def read(self, ref: str, part: int | None = None) -> dict:
        d = self.con.execute("SELECT id, source, title, nchunks FROM docs WHERE ref = ?", (ref,)).fetchone()
        if not d:
            return {"ok": False, "error": "no document %r in the index" % ref}
        if part is not None:
            c = self.con.execute("SELECT heading, text FROM chunks WHERE doc_id = ? AND ord = ?",
                                 (d["id"], int(part))).fetchone()
            if not c:
                return {"ok": False, "error": "%r has parts 0..%d; no part %s" % (ref, d["nchunks"] - 1, part)}
            return {"ok": True, "ref": ref, "source": d["source"], "part": int(part), "parts": d["nchunks"],
                    "heading": c["heading"], "text": c["text"]}
        outline = [{"part": r["ord"], "heading": r["heading"]} for r in
                   self.con.execute("SELECT ord, heading FROM chunks WHERE doc_id = ? ORDER BY ord", (d["id"],))]
        return {"ok": True, "ref": ref, "source": d["source"], "parts": d["nchunks"], "outline": outline}

    def status(self) -> dict:
        meta = {r[0]: r[1] for r in self.con.execute("SELECT k, v FROM meta")}
        per = {r["source"]: r["n"] for r in self.con.execute("SELECT source, COUNT(*) AS n FROM docs GROUP BY source")}
        size = self.path.stat().st_size if self.path.is_file() else 0
        return {"db": str(self.path), "size_mb": round(size / 1e6, 1),
                "docs": self.con.execute("SELECT COUNT(*) FROM docs").fetchone()[0],
                "chunks": self.con.execute("SELECT COUNT(*) FROM chunks").fetchone()[0],
                "vectors": self.con.execute("SELECT COUNT(*) FROM vecs").fetchone()[0],
                "by_source": per, "model": meta.get("model", "?"),
                "built_at": (time.strftime("%Y-%m-%d %H:%M", time.localtime(float(meta["built_at"])))
                             if meta.get("built_at") else "never")}


def meta_of(path: Path) -> dict:
    """Another index's meta (krew's): what model made its vectors, when it was built."""
    try:
        con = connect(Path(path), create=False)
    except sqlite3.Error:
        return {}
    try:
        return {r[0]: r[1] for r in con.execute("SELECT k, v FROM meta")}
    except sqlite3.Error:
        return {}
    finally:
        con.close()
