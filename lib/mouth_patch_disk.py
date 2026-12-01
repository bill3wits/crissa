"""The finished mouth patches' DISK tier, filled ahead at install (the User 2026-10-24: "every painted patch for each
loop frame and tile could be built ahead <- we do this for all ascii frames too at first install too. Add it there").

lib/mouth_patch keeps what a paint made in memory, so a frame x tile is painted once per process. This tier keeps it on
disk, and the conductor's own build (house-conductor.py --mouth-patch-prefill, started by the conductor at boot, held
while she is on air) paints every hub loop frame x every tile that loop's playlist can paint into it ahead of time,
the way the desk Wall builds her ASCII pictures (lib/wall_ascii_disk.py). Measured 2026-10-24 on the v2 desk bench
(1280x720, v2-listen-screen, one line six times): a cold store painted 132 of 285 semiframes (composite p50 43.6 ms),
the warm one 303 of 285 with 5 skipped (composite p50 1.3 ms).

Exact: an entry is lib/mouth_patch's own (the box where the finished frame differs from the film frame, the film's
digest there, those pixels, the paint's side record) under the paint's whole key, with an adler32 of its payload (a
mismatch deletes the file and reads as a miss). The directory names the CODE that painted it (mouth_patch.code_print:
the conductor and every lib/ module, numpy, OpenCV), so new code is a new directory and never an old picture; the
key names the dials, the library files and the frame, so a retune is a miss, never a stale patch.

Layout: <state home>/cache/mouth-patch/<code print>/<key[:2]>/<key>.mpt: b"MPT1", u32 header length, a JSON header
(bbox, roi shape and dtype, adler32, the side record), the film digest (16 bytes), the pixels.

Budget: config/mouth-patch.json (each dial with the measurement that set it); over it, another code print's directory
goes first (dead: never servable), then the build stops. Progress: <code print>/progress.json, which
lib/crissa_build.build_view reads beside the ASCII build's.

On: HOUSE_MOUTH_PATCH_DISK=1|0; unset = the patch store's own default (lib/mouth_patch.enabled).
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import struct
import threading
import time
import zlib
from pathlib import Path

import numpy as np

GB = 1 << 30


def drop_idle_hours(env=None, cfg=None) -> float:
    """HOUSE_MOUTH_PATCH_DROP_IDLE_H, else config `drop_idle_hours`: how long another print's directory must sit unwritten before the
    budget may drop it (0 = any, as before 2026-11-13)."""
    e = os.environ if env is None else env
    raw = e.get("HOUSE_MOUTH_PATCH_DROP_IDLE_H")
    if raw in (None, ""):
        raw = (cfg if cfg is not None else config()).get("drop_idle_hours", 0)
    try:
        return max(0.0, float(raw or 0))
    except (TypeError, ValueError):
        return 0.0


def newest_mtime(d: Path) -> float:
    """The latest write in a print's directory: itself, its progress file and its first-level folders (an entry lands in <key[:2]>/)."""
    best = 0.0
    try:
        best = d.stat().st_mtime
        for x in d.iterdir():
            try:
                best = max(best, x.stat().st_mtime)
            except OSError:
                continue
    except OSError:
        pass
    return best
MAGIC = b"MPT1"
ROOT = Path(__file__).resolve().parents[1]


def config(path=None) -> dict:
    try:
        return json.loads(Path(path or ROOT / "config" / "mouth-patch.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def enabled(env=None) -> bool:
    env = os.environ if env is None else env
    raw = str(env.get("HOUSE_MOUTH_PATCH_DISK", "")).strip().lower()
    if raw in ("0", "false", "no", "off"):
        return False
    if raw in ("1", "true", "yes", "on"):
        return True
    import mouth_patch
    return mouth_patch.enabled(env)


def prefill_enabled(env=None) -> bool:
    env = os.environ if env is None else env
    return enabled(env) and str(env.get("HOUSE_MOUTH_PATCH_PREFILL", "1")).strip().lower() not in (
        "0", "false", "no", "off")


def root(home=None) -> Path:
    if home is None and os.environ.get("HOUSE_MOUTH_PATCH_DISK_DIR"):
        return Path(os.environ["HOUSE_MOUTH_PATCH_DISK_DIR"])
    import crissa_home
    return Path(home or crissa_home.HOME) / "cache" / "mouth-patch"


def cap_bytes(free: int, used: int, cfg=None, env=None) -> int:
    """How much this tier may hold: the config's share of the disk it may still take (free + what it holds now), up to
    its ceiling, never leaving less than its floor free. HOUSE_MOUTH_PATCH_DISK_GB overrides."""
    env = os.environ if env is None else env
    cfg = config() if cfg is None else cfg
    if env.get("HOUSE_MOUTH_PATCH_DISK_GB"):
        try:
            return int(float(env["HOUSE_MOUTH_PATCH_DISK_GB"]) * GB)
        except ValueError:
            pass
    share = float(cfg.get("disk_share_of_free", 0.0))
    ceil = float(cfg.get("max_gb", 0.0)) * GB
    floor = float(cfg.get("keep_free_gb", 0.0)) * GB
    room = free + used
    return int(max(0.0, min(share * room, ceil, used + max(0.0, free - floor))))


def _dir_bytes(p: Path) -> int:
    n = 0
    for dp, _, fs in os.walk(p):
        for f in fs:
            try:
                n += os.path.getsize(os.path.join(dp, f))
            except OSError:
                pass
    return n


def _json_safe(v):
    if isinstance(v, dict):
        return {str(k): _json_safe(x) for k, x in v.items()}
    if isinstance(v, (list, tuple)):
        return [_json_safe(x) for x in v]
    if isinstance(v, np.ndarray):
        return v.tolist()
    if isinstance(v, (np.floating, np.integer, np.bool_)):
        return v.item()
    if v is None or isinstance(v, (bool, int, float, str)):
        return v
    return str(v)


# THE PACKED FORM (engine at 48 step 3, 1c 2026-11-08: a library's prebake <= ~1 GB): an entry file holds the header only (bbox, side record, the blob's id) and the
# pixels live ONCE in <dir>/blob/<id>.bin - the film digest + the differing box as LOSSLESS webp (measured on 150 forward patches, mean box 205x312x3: 25 % of raw,
# 0.8 ms to decode; png 40 %, zlib 56 %, zstd 61 %) - so the same picture under different keys (a class that paints another's tile: 18,411 keys, 6,859 distinct pictures
# on talk-map-1) is stored once. Encoding is checked at write time (decode, compare, else the raw bytes), so a read is bit-exact. Kill HOUSE_MOUTH_PATCH_PACK=0 (v1 files;
# v1 files are still read either way).
MAGIC2 = b"MPT2"


def pack_enabled(env=None) -> bool:
    env = os.environ if env is None else env
    return str(env.get("HOUSE_MOUTH_PATCH_PACK", "1")).strip().lower() not in ("0", "false", "no", "off")


# A PLAYED LINE'S PATCHES RAW (crissa-ed 2026-11-21, the paint ahead's store write measured: lossless webp + its check = 34 ms on a quiet core,
# ~70 ms in a loaded build worker, three-quarters of a worker's job; the disk write itself 0.03 ms): while RAW_BLOBS is set (the conductor's
# build sets it only around a paint-ahead bake, HOUSE_MOUTH_PAINT_AHEAD), a blob is the box's raw bytes - the readers already take "raw", the
# entry's key is the same, a read is bit-exact. Default False: every other write is webp as before.
RAW_BLOBS = False
RAW_WRITTEN: list = []          # (time, entry path, blob path, blob id, bytes) of each patch written while RAW_BLOBS was set


def drop_raw_written(tier, older_than_s: float, now: float | None = None) -> tuple:
    """A PLAYED LINE'S RAW PATCHES DROPPED (2026-11-21, the foreman's rule: over a moving loop they are never asked for again): every patch written
    raw more than `older_than_s` ago is removed - its entry only if the entry still names that raw blob (a later webp write under the same key,
    a take's or a tile library's patch, is never touched), its blob with it. (n removed, bytes)."""
    now = time.time() if now is None else now
    keep, n, freed = [], 0, 0
    for rec in RAW_WRITTEN:
        t, ep, bp, bid, nb = rec
        if t > now - float(older_than_s):
            keep.append(rec)
            continue
        try:
            raw = Path(ep).read_bytes()
            if raw[:4] == MAGIC2:
                hn = struct.unpack("<I", raw[4:8])[0]
                hdr = json.loads(raw[8:8 + hn])
                if hdr.get("enc") == "raw" and hdr.get("blob") == bid:
                    Path(ep).unlink(missing_ok=True)
                    freed += len(raw)
            if bp and Path(bp).exists():
                Path(bp).unlink(missing_ok=True)
                freed += int(nb)
            n += 1
        except (OSError, ValueError):
            continue
    RAW_WRITTEN[:] = keep
    if tier is not None and freed:
        with tier.lock:
            tier.used = max(0, tier.used - freed)
    return n, freed


def encode_blob(bdig: bytes, roi: np.ndarray) -> tuple[bytes, str]:
    """(blob bytes, encoding): film digest + lossless webp of the box, or the raw bytes where webp cannot hold it exactly."""
    a = np.ascontiguousarray(roi)
    if RAW_BLOBS:
        return bytes(bdig) + a.tobytes(), "raw"
    if a.dtype == np.uint8 and a.ndim == 3 and a.shape[2] == 3 and a.shape[0] >= 1 and a.shape[1] >= 1:
        try:
            import cv2
            ok, buf = cv2.imencode(".webp", a, [cv2.IMWRITE_WEBP_QUALITY, 101])
            if ok:
                back = cv2.imdecode(buf, cv2.IMREAD_COLOR)
                if back is not None and back.shape == a.shape and np.array_equal(back, a):
                    return bytes(bdig) + buf.tobytes(), "webp"
        except Exception:  # noqa: BLE001 - raw below
            pass
    return bytes(bdig) + a.tobytes(), "raw"


def decode_blob(blob: bytes, enc: str, shape, dtype):
    bdig, body = blob[:16], blob[16:]
    if enc == "webp":
        import cv2
        roi = cv2.imdecode(np.frombuffer(body, np.uint8), cv2.IMREAD_COLOR)
        if roi is None or list(roi.shape) != list(shape):
            return None
    else:
        roi = np.frombuffer(body, dtype=np.dtype(dtype)).reshape(shape)
    return bdig, roi


def blob_id(blob: bytes) -> str:
    return hashlib.blake2b(blob, digest_size=16).hexdigest()


def pack(ent) -> bytes:
    bbox, bdig, roi, side = ent
    hdr = {"bbox": list(bbox) if bbox is not None else None, "side": _json_safe(side or {})}
    body = b""
    if roi is not None:
        a = np.ascontiguousarray(roi)
        hdr.update(shape=list(a.shape), dtype=a.dtype.str)
        body = bytes(bdig) + a.tobytes()
    hdr["adler"] = zlib.adler32(body)
    h = json.dumps(hdr, separators=(",", ":")).encode()
    return MAGIC + struct.pack("<I", len(h)) + h + body


def unpack(raw: bytes):
    if raw[:4] != MAGIC:
        return None
    n = struct.unpack("<I", raw[4:8])[0]
    hdr = json.loads(raw[8:8 + n])
    body = raw[8 + n:]
    if zlib.adler32(body) != hdr.get("adler"):
        return None
    side = hdr.get("side") or {}
    if hdr.get("bbox") is None:
        return (None, b"", None, side)
    roi = np.frombuffer(body[16:], dtype=np.dtype(hdr["dtype"])).reshape(hdr["shape"])
    return (tuple(hdr["bbox"]), body[:16], roi, side)


class DiskTier:
    """One code print's directory. get() is a file read; put() writes atomically, refusing past the budget."""

    def __init__(self, print_: str, home=None, log=print, env=None, cfg=None):
        self.base = root(home)
        self.dir = self.base / print_
        self.log = log
        self.env = os.environ if env is None else env
        self.cfg = config() if cfg is None else cfg
        self.lock = threading.Lock()
        self.stats = {"read": 0, "miss": 0, "bad": 0, "wrote": 0, "refused_budget": 0}
        self.used = 0
        self.cap = 0
        self._sized = False

    def path(self, key: bytes) -> Path:
        h = key.hex()
        return self.dir / h[:2] / (h + ".mpt")

    def blob_path(self, bid: str) -> Path:
        return self.dir / "blob" / bid[:2] / (bid + ".bin")

    def _unpack2(self, raw: bytes):
        n = struct.unpack("<I", raw[4:8])[0]
        hdr = json.loads(raw[8:8 + n])
        if zlib.adler32(raw[8 + n:]) != hdr.get("adler"):
            return None
        side = hdr.get("side") or {}
        if hdr.get("bbox") is None:
            return (None, b"", None, side)
        blob = self.blob_path(hdr["blob"]).read_bytes()
        if blob_id(blob) != hdr["blob"]:
            return None
        got = decode_blob(blob, hdr.get("enc", "raw"), hdr["shape"], hdr["dtype"])
        if got is None:
            return None
        return (tuple(hdr["bbox"]), got[0], got[1], side)

    def get(self, key: bytes):
        p = self.path(key)
        try:
            raw = p.read_bytes()
        except OSError:
            self.stats["miss"] += 1
            return None
        try:
            ent = self._unpack2(raw) if raw[:4] == MAGIC2 else unpack(raw)
        except (ValueError, KeyError, struct.error, OSError):
            ent = None
        if ent is None:
            self.stats["bad"] += 1
            try:
                p.unlink()
            except OSError:
                pass
            return None
        self.stats["read"] += 1
        return ent

    # THE INDEX (engine at 48 step 3, prefetch): the build notes, for every key it makes or finds, the (clip, film frame, class) it was for, in <dir>/index.jsonl, so the
    # glass can read the next frames' patches off the paint thread without computing their keys (the maps-ahead pattern, learned instead of enumerated).
    def index_append(self, clip: str, frame: int, cls, keyhex: str) -> None:
        seen = self.__dict__.setdefault("_idx_seen", set())
        if keyhex in seen:
            return
        seen.add(keyhex)
        try:
            self.dir.mkdir(parents=True, exist_ok=True)
            with open(self.dir / "index.jsonl", "a", encoding="utf-8") as f:
                f.write(json.dumps([clip, int(frame), cls, keyhex], separators=(",", ":")) + "\n")
        except OSError:
            pass

    # THE INDEX IS NEVER READ ON THE PAINT (crissa-77 for crissa-38, 2026-11-14 04:3x; py-spy on a fresh bench's FIRST line: 1,297 of
    # its 1,305 composite samples were index_get json-parsing the WHOLE index.jsonl on the paint thread - 48k lines there, 775k on his Mobile
    # cache, and again every time the file grew, which it does all the while a build writes - so the first line skipped 20-95 % with every key a
    # hit). Now a loader thread reads only the bytes appended since its last read, and index_get answers from what is loaded so far: never a
    # wait. index_warm() starts it (the bench does at boot); index_ready() = loaded up to the file's size at least once. Kill
    # HOUSE_MOUTH_INDEX_BG=0 (the whole file re-read in the caller, as before).
    def index_warm(self) -> None:
        if self.__dict__.get("_idx_thread") is not None:
            return
        self._idx_lock = threading.Lock()
        self._idx_map: dict = {}
        self._idx_off = 0
        self._idx_ready = False
        t = threading.Thread(target=self._idx_loop, name="patch-index", daemon=True)
        self._idx_thread = t
        t.start()

    def _idx_read_new(self) -> None:
        p = self.dir / "index.jsonl"
        try:
            size = p.stat().st_size
        except OSError:
            self._idx_ready = True
            return
        if size < self._idx_off:                 # rewritten: start again
            with self._idx_lock:
                self._idx_map = {}
            self._idx_off = 0
        if size > self._idx_off:
            with open(p, "rb") as f:
                f.seek(self._idx_off)
                data = f.read(size - self._idx_off)
            cut = data.rfind(b"\n") + 1
            add: dict = {}
            for line in data[:cut].splitlines():
                try:
                    a, b, k, h = json.loads(line)
                except ValueError:
                    continue
                add.setdefault((a, int(b), k), []).append(h)
            with self._idx_lock:
                for kk, v in add.items():
                    self._idx_map.setdefault(kk, []).extend(v)
            self._idx_off += cut
        self._idx_ready = True

    def _idx_loop(self) -> None:
        while True:
            try:
                self._idx_read_new()
            except Exception:  # noqa: BLE001 - the index is a hint; the paint never depends on it
                pass
            time.sleep(1.0)

    def index_ready(self) -> bool:
        return bool(self.__dict__.get("_idx_ready"))

    def index_get(self, clip: str, frame: int, cls, limit: int = 16) -> list:
        """The keys (bytes) noted for (clip, frame, class), from the loader's map (index_warm): never a file read here."""
        if str(self.env.get("HOUSE_MOUTH_INDEX_BG", "1")).strip().lower() in ("0", "false", "off", "no"):
            return self._index_get_inline(clip, frame, cls, limit)
        if self.__dict__.get("_idx_thread") is None:
            self.index_warm()
        with self._idx_lock:
            hs = list(self._idx_map.get((clip, int(frame), cls), [])[:limit])
        return [bytes.fromhex(h) for h in hs]

    def index_frames(self, clip: str, frames) -> list:
        """Every key noted for these frames of a clip, any class (the warm-up at a clip load)."""
        if self.__dict__.get("_idx_thread") is None:
            return []
        want = {int(f) for f in frames}
        with self._idx_lock:
            hs = [h for (a, b, _k), v in self._idx_map.items() if a == clip and b in want for h in v]
        return [bytes.fromhex(h) for h in hs]

    def _index_get_inline(self, clip: str, frame: int, cls, limit: int = 16) -> list:
        """The old way (kill switch): the whole file re-read when it has grown, in the caller."""
        p = self.dir / "index.jsonl"
        try:
            size = p.stat().st_size
        except OSError:
            return []
        c = self.__dict__.get("_idx")
        if c is None or c[0] != size:
            m: dict = {}
            try:
                for line in p.read_text(encoding="utf-8").splitlines():
                    try:
                        a, b, k, h = json.loads(line)
                    except ValueError:
                        continue
                    m.setdefault((a, int(b), k), []).append(h)
            except OSError:
                return []
            c = self._idx = (size, m)
        return [bytes.fromhex(h) for h in c[1].get((clip, int(frame), cls), [])[:limit]]

    def has(self, key: bytes) -> bool:
        return self.path(key).exists()

    def size_up(self) -> None:
        """What every directory holds and what the budget is: once, before the first write."""
        self.base.mkdir(parents=True, exist_ok=True)
        used = _dir_bytes(self.base)
        try:
            free = shutil.disk_usage(self.base).free
        except OSError:
            free = 0
        self.used = used
        self.cap = cap_bytes(free, used, self.cfg, self.env)
        # ONE SHARE OF THE ROOM PER BUILD PROCESS (crissa-77 2026-11-14, the build's workers): each process counts only its own writes, so
        # K+1 of them would each fill the whole room; each gets (cap - used) / (K+1) from what is there when it starts.
        n = _share(self.env)
        if n > 1:
            self.cap = int(used + max(0, self.cap - used) / n)
        self._sized = True

    def make_room(self, need: int) -> bool:
        """Dead first: another code print's directory is never servable again - unless a conductor is still writing or reading it.
        NEVER ANOTHER SESSION'S PRINT (crissa-77, 2026-11-13, his Composer bench: the whole-library build, ~70 GB of jobs against its
        budget, dropped a 6 GB print mid-session): a directory written within HOUSE_MOUTH_PATCH_DROP_IDLE_H hours (config `drop_idle_hours`) may
        belong to a conductor still running on other code (the Wall, another bench sharing the store), so it is kept and the build stops
        on the budget instead. Kill HOUSE_MOUTH_PATCH_DROP_IDLE_H=0 (drop any other print, oldest first, as before)."""
        idle_h = drop_idle_hours(self.env, self.cfg)
        for d in sorted((x for x in self.base.iterdir() if x.is_dir() and x != self.dir),
                        key=lambda x: x.stat().st_mtime):
            if self.used + need <= self.cap:
                break
            if idle_h > 0 and (time.time() - newest_mtime(d)) < idle_h * 3600.0:
                continue
            n = _dir_bytes(d)
            shutil.rmtree(d, ignore_errors=True)
            self.used -= n
            self.log("[mouth-patch] disk: dropped %s (another code print, %.2f GB)" % (d.name, n / GB))
        return self.used + need <= self.cap

    def put(self, key: bytes, ent) -> bool:
        bbox, bdig, roi, side = ent
        blob = bid = None
        if pack_enabled(self.env) and bbox is not None and roi is not None:
            blob, enc = encode_blob(bdig, roi)
            bid = blob_id(blob)
            a = np.ascontiguousarray(roi)
            hdr = {"bbox": list(bbox), "side": _json_safe(side or {}), "shape": list(a.shape), "dtype": a.dtype.str, "enc": enc, "blob": bid}
            hdr["adler"] = zlib.adler32(b"")
            h = json.dumps(hdr, separators=(",", ":")).encode()
            raw = MAGIC2 + struct.pack("<I", len(h)) + h
        else:
            raw = pack(ent)
        with self.lock:
            if not self._sized:
                self.size_up()
            bp = self.blob_path(bid) if bid else None
            new_blob = bool(bp is not None and not bp.exists())
            need = len(raw) + (len(blob) if new_blob else 0)
            if self.used + need > self.cap and not self.make_room(need):
                self.stats["refused_budget"] += 1
                return False
            try:
                if new_blob:
                    bp.parent.mkdir(parents=True, exist_ok=True)
                    tb = bp.with_suffix(".tmp%d" % os.getpid())
                    tb.write_bytes(blob)
                    os.replace(tb, bp)
                    self.stats["blobs"] = self.stats.get("blobs", 0) + 1
                else:
                    self.stats["blob_shared"] = self.stats.get("blob_shared", 0) + (1 if bp is not None else 0)
                p = self.path(key)
                p.parent.mkdir(parents=True, exist_ok=True)
                tmp = p.with_suffix(".tmp%d" % os.getpid())
                tmp.write_bytes(raw)
                os.replace(tmp, p)
                if RAW_BLOBS and bid:
                    RAW_WRITTEN.append((time.time(), str(p), str(bp) if (bp is not None and new_blob) else "", bid, len(blob) if new_blob else 0))
            except OSError:
                return False
            self.used += need
            self.stats["wrote"] += 1
            return True

    def progress(self, st: dict) -> None:
        """progress.json for the build child, progress-w<N>.json for sweep worker N; each through its own temp name (pid), never a shared one."""
        try:
            self.dir.mkdir(parents=True, exist_ok=True)
            w = _worker(self.env)
            name = "progress.json" if w == 0 else ("progress-w%d.json" % w)
            tmp = self.dir / (".%s.%d.tmp" % (name, os.getpid()))
            tmp.write_text(json.dumps(dict(st, disk_used=self.used, disk_cap=self.cap, at=time.time(), worker=w)))
            os.replace(tmp, self.dir / name)
        except OSError:
            pass

    def state(self) -> dict:
        return dict(self.stats, dir=str(self.dir), used_gb=round(self.used / GB, 3), cap_gb=round(self.cap / GB, 2))


def _worker(env=None) -> int:
    try:
        return max(0, int((os.environ if env is None else env).get("HOUSE_MOUTH_PREFILL_WORKER", "0") or 0))
    except ValueError:
        return 0


def _share(env=None) -> int:
    try:
        return max(1, int((os.environ if env is None else env).get("HOUSE_MOUTH_PREFILL_SHARE", "1") or 1))
    except ValueError:
        return 1


def progress_view(home=None) -> dict | None:
    """The newest build's progress.json (lib/crissa_build.build_view shows it beside the ASCII build), with its sweep workers'
    progress-w<N>.json summed in (jobs, totals, loops), so the bar counts every process of the build."""
    best = None
    try:
        for d in os.scandir(root(home)):
            if d.is_dir():
                try:
                    st = json.loads((Path(d.path) / "progress.json").read_text(encoding="utf-8"))
                except (OSError, ValueError):
                    continue
                if best is None or float(st.get("at") or 0) > float(best.get("at") or 0):
                    best = dict(st, _dir=d.path)
    except OSError:
        return None
    if best is not None:
        for f in sorted(Path(best["_dir"]).glob("progress-w*.json")):
            try:
                w = json.loads(f.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            for k in ("total", "jobs_done", "painted", "had"):
                best[k] = int(best.get(k) or 0) + int(w.get(k) or 0)
            best["loops"] = list(best.get("loops") or []) + list(w.get("loops") or [])
            best["loops_done"] = list(best.get("loops_done") or []) + list(w.get("loops_done") or [])
            best["workers"] = int(best.get("workers") or 0) + 1
        best.pop("_dir", None)
    return best
