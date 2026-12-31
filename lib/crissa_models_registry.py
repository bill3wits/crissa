"""Dynamic local model registry beside read-only config/tested-pulls.json (Build 32 §3).

Master kill switch: CRISSA_MODELS_REGISTRY (default "0").
When off:
  - Only read-only config/tested-pulls.json brain entries are read; <state home>/models-registry.json is untouched.
  - Panel routes GET/POST /v1/brain/registry return 404.
  - model-pull skill is hidden by modules/ear/crissa_bridge/skills.py.
  - model_registry tool is not offered by display_call.tools().

Safety invariants:
  - Atomic writes (tempfile + fsync + os.replace, 0o600, dated backup) with symlink guards.
  - Inspect & Gate never downloads anything; enforces disk floor (< 89% used, > 45 GB free,
    free_gb >= need_gb + margin_gb) and licence / use_restriction tick.
  - Container qualification is supervisor-driven (argv-only docker command, :ro weights mount,
    no-egress or loopback-only publish, pinned engine_image_digest, max 3 structured flag retries
    validated strictly by crissa_brain_flags.validate_flags, fail-closed auto-rollback).
  - Promote/replace hard-refuses any status other than "verified".
  - Delete requires strict confirm_delete=True + confirm_id == id, refuses "tested-default",
    refuses active serving entry, refuses symlinks / paths escaping models_root, never deletes
    models_root itself, and returns exact freed_bytes / freed_gb.
  - Zero "her" / "she" in user-facing text.
"""
from __future__ import annotations

import json
import math
import os
import re
import shutil
import stat
import tempfile
import time
from pathlib import Path
from typing import Callable

import crissa_brain_flags as bf

SWITCH_ENV = "CRISSA_MODELS_REGISTRY"
REGISTRY_FILE = "models-registry.json"
TESTED_PULLS_REL = Path("config") / "tested-pulls.json"
SCHEMA_VERSION = 1

MAX_QUALIFY_RETRIES = 3
DISK_LIMIT_PCT = 89
DISK_FREE_FLOOR_GB = 45.0
DEFAULT_MARGIN_GB = 2.0
GB = 1e9

VALID_ENGINES = ("sglang", "vllm")
VALID_STATUSES = ("tested-default", "verified", "candidate", "failed", "retired")
USER_STATUSES = ("verified", "candidate", "failed", "retired")

SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{0,63}$")
REPO_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*/[A-Za-z0-9][A-Za-z0-9._-]*$")
SHELL_META_RE = re.compile(r"[;&|`$><\r\n\x00\\]")
IMAGE_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._/:@-]{2,255}$")
DIGEST_RE = re.compile(r"@sha256:[0-9a-fA-F]{64}$")
TAG_RE = re.compile(r":([A-Za-z0-9][A-Za-z0-9._-]{0,127})$")
DOCKER_NET_RE = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9_.-]{0,127}$")
FLOATING_TAGS = frozenset({"latest", "main", "master", "edge", "nightly"})
DISALLOWED_LOOPBACK_NETS = frozenset({"bridge", "host", "default", ""})
UNPINNED_REFS = frozenset({"", "main", "master", "latest", "head"})
_TRUE = ("1", "on", "true", "yes")
_FALSE = ("", "0", "off", "false", "no")


def on(env=None) -> bool:
    """True when CRISSA_MODELS_REGISTRY is enabled (ships default '0')."""
    e = os.environ if env is None else env
    return str(e.get(SWITCH_ENV, "0")).strip().lower() in _TRUE


def _root() -> Path:
    return Path(__file__).resolve().parent.parent


def _home(home=None) -> Path:
    if home:
        return Path(home)
    import crissa_home  # noqa: PLC0415
    return Path(crissa_home.home())


def models_root(home=None, env=None) -> Path:
    """Return the user-owned allowed model root directory."""
    e = os.environ if env is None else env
    raw = str(e.get("CRISSA_MODELS_ROOT") or "").strip()
    if raw:
        return Path(raw).expanduser()
    return _home(home) / "models"


def registry_path(home=None) -> Path:
    return _home(home) / REGISTRY_FILE


def tested_pulls_path(path=None, env=None) -> Path:
    if path is not None:
        return Path(path)
    e = os.environ if env is None else env
    raw = str(e.get("CRISSA_RENDER_PULL_LIST") or "").strip()
    if raw:
        return Path(raw).expanduser()
    return _root() / TESTED_PULLS_REL


# ---- atomic persistence & backups ------------------------------------------------------------------------------------
def _atomic_write_bytes(target: Path, data: bytes, mode: int = 0o600) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=target.name + ".", suffix=".tmp", dir=str(target.parent))
    try:
        try:
            os.fchmod(fd, mode)
        except OSError:
            pass
        with os.fdopen(fd, "wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp_name, target)
    except Exception:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise


def _backup_stamp() -> str:
    now = time.time()
    base = time.strftime("%Y%m%d-%H%M%S", time.localtime(now))
    us = int((now - int(now)) * 1_000_000)
    return "%s-%06d" % (base, us)


def _dated_backup(target: Path) -> str:
    if not target.exists():
        return ""
    st = os.lstat(target)
    if not stat.S_ISREG(st.st_mode):
        raise ValueError("Refusing to back up non-regular file: %s" % target.name)
    bak = target.with_name("%s.bak-%s" % (target.name, _backup_stamp()))
    _atomic_write_bytes(bak, target.read_bytes(), mode=0o600)
    return str(bak)


def _ensure_regular_target(target: Path, allowed_root: Path) -> None:
    if target.is_symlink():
        raise ValueError("Refusing to access symlinked registry file: %s" % target.name)
    root_res = allowed_root.resolve()
    parent_res = target.parent.resolve() if target.parent.exists() else Path(os.path.realpath(str(target.parent)))
    try:
        parent_res.relative_to(root_res)
    except ValueError as exc:
        raise ValueError("Registry path escapes state home.") from exc
    if target.exists():
        st = os.lstat(target)
        if not stat.S_ISREG(st.st_mode):
            raise ValueError("Registry file is not a regular file.")


# ---- validation & path hygiene ---------------------------------------------------------------------------------------
def validate_slug(entry_id: str) -> str:
    s = str(entry_id or "").strip()
    if not SLUG_RE.match(s):
        raise ValueError("Invalid model id %r; expected ^[a-z0-9][a-z0-9._-]{0,63}$." % (entry_id,))
    return s


def validate_repo(repo: str) -> str:
    r = str(repo or "").strip()
    if not REPO_RE.match(r) or ".." in r:
        raise ValueError("Invalid repository %r; expected org/name." % (repo,))
    return r


def validate_revision(revision: str) -> str:
    rev = str(revision or "").strip()
    if not rev or rev.lower() in UNPINNED_REFS or SHELL_META_RE.search(rev) or any(ch.isspace() for ch in rev):
        raise ValueError("Revision %r must be a pinned non-empty commit SHA or ref." % (revision,))
    return rev


def validate_engine(engine: str) -> str:
    eng = str(engine or "").strip().lower()
    if eng not in VALID_ENGINES:
        raise ValueError("Unsupported engine %r; expected 'sglang' or 'vllm'." % (engine,))
    return eng


def validate_image_digest(image: str) -> str:
    img = str(image or "").strip()
    if not img or SHELL_META_RE.search(img) or not IMAGE_RE.match(img):
        raise ValueError("Invalid engine_image_digest %r; must be a pinned image reference or digest." % (image,))
    if DIGEST_RE.search(img):
        return img
    # Check tag only on the final path segment (so registry:port/repo is not mistaken for a tag).
    last_seg = img.rsplit("/", 1)[-1]
    m = TAG_RE.search(last_seg)
    if not m:
        raise ValueError("engine_image_digest %r must include @sha256:<64 hex> or an explicit non-floating :tag." % (image,))
    if m.group(1).lower() in FLOATING_TAGS:
        raise ValueError("engine_image_digest %r uses a floating tag (%r); pin a digest or fixed version tag." % (image, m.group(1)))
    return img


def _sanitize_local_path(raw_path: str, mroot: Path) -> str:
    """Return a clean display path inside models_root without leaking unrelated host system paths."""
    s = str(raw_path or "").strip()
    if not s:
        return ""
    try:
        p = Path(s).expanduser()
        root_res = mroot.resolve(strict=False)
        if p.is_absolute():
            p_res = p.resolve(strict=False)
            if p_res.is_relative_to(root_res) and p_res != root_res:
                return str(p_res.relative_to(root_res))
            return ""
        # Reject relative traversal outside models_root.
        if ".." in p.parts:
            return ""
        return p.as_posix()
    except (OSError, ValueError):
        return ""


def _resolve_within_models_root(raw_path: str, mroot: Path, *, strict: bool = False) -> Path:
    """Resolve `raw_path` and verify it sits strictly inside `mroot` (no symlinks, never equals mroot)."""
    s = str(raw_path or "").strip()
    if not s or "\x00" in s or SHELL_META_RE.search(s):
        raise ValueError("Invalid local_path.")
    mroot_res = mroot.resolve(strict=False)
    p = Path(s).expanduser()
    if not p.is_absolute():
        p = mroot_res / p
    if p.is_symlink():
        raise ValueError("Refused: local_path must not be a symlink.")
    # Walk existing parent components up to mroot_res checking none are symlinks.
    cur = p.parent
    while cur != cur.parent:
        if cur == mroot_res:
            break
        if cur.is_symlink():
            raise ValueError("Refused: local_path traverses a symlink.")
        cur = cur.parent
    try:
        p_res = p.resolve(strict=strict)
    except FileNotFoundError as exc:
        raise ValueError("local_path does not exist.") from exc
    if not p_res.is_relative_to(mroot_res):
        raise ValueError("Refused: local_path resolves outside the allowed models root.")
    if p_res == mroot_res:
        raise ValueError("Refused: local_path cannot be the models root directory itself.")
    return p_res


def _dir_size_bytes(path: Path) -> int:
    if not path.exists() or path.is_symlink():
        return 0
    total = 0
    if path.is_file():
        try:
            return os.lstat(path).st_size
        except OSError:
            return 0
    for dirpath, dirnames, filenames in os.walk(path, followlinks=False):
        dirnames[:] = [d for d in dirnames if not (Path(dirpath) / d).is_symlink()]
        for fn in filenames:
            fp = Path(dirpath) / fn
            try:
                st = os.lstat(fp)
                if stat.S_ISREG(st.st_mode):
                    total += st.st_size
            except OSError:
                continue
    return total


def validate_entry(raw: dict, *, allow_tested_default: bool = False) -> dict:
    if not isinstance(raw, dict):
        raise ValueError("Registry entry must be a JSON object.")
    eid = validate_slug(raw.get("id"))
    repo = validate_repo(raw.get("repo"))
    revision = validate_revision(raw.get("revision"))
    engine = validate_engine(raw.get("engine"))
    digest = validate_image_digest(raw.get("engine_image_digest"))
    flags = bf.validate_flags(raw.get("flags") or {})
    status = str(raw.get("status") or "candidate").strip().lower()
    allowed_statuses = VALID_STATUSES if allow_tested_default else USER_STATUSES
    if status not in allowed_statuses:
        raise ValueError("Invalid status %r; expected one of: %s." % (status, ", ".join(allowed_statuses)))
    licence = str(raw.get("licence") if raw.get("licence") is not None else (raw.get("license") or "")).strip()[:200]
    use_res = raw.get("use_restriction", False)
    if not isinstance(use_res, bool):
        raise ValueError("use_restriction must be a boolean.")
    ura = raw.get("use_restriction_accepted", False)
    if not isinstance(ura, bool):
        raise ValueError("use_restriction_accepted must be a boolean.")
    promoted = raw.get("promoted", False)
    if not isinstance(promoted, bool):
        raise ValueError("promoted must be a boolean.")
    promoted_at = str(raw.get("promoted_at") or "")[:64]
    size_raw = raw.get("size_bytes", 0)
    if isinstance(size_raw, bool) or not isinstance(size_raw, int) or size_raw < 0:
        raise ValueError("size_bytes must be a non-negative integer.")
    summary = str(raw.get("test_summary") or "")[:2000]
    local_path = str(raw.get("local_path") or "").strip()
    if local_path and (SHELL_META_RE.search(local_path) or "\x00" in local_path):
        raise ValueError("local_path contains disallowed characters.")
    return {
        "id": eid,
        "repo": repo,
        "revision": revision,
        "local_path": local_path,
        "engine": engine,
        "engine_image_digest": digest,
        "flags": flags,
        "licence": licence,
        "use_restriction": use_res,
        "use_restriction_accepted": ura,
        "status": status,
        "promoted": promoted,
        "promoted_at": promoted_at,
        "test_summary": summary,
        "size_bytes": size_raw,
    }


def _extra_rows_on(env=None) -> bool:
    e = os.environ if env is None else env
    return str(e.get("CRISSA_BRAIN_ROWS_EXTRA", "0")).strip().lower() in _TRUE


# ---- read-only tested defaults & user registry store -----------------------------------------------------------------
def load_tested_defaults(path=None, env=None, *, include_extra: bool = False) -> list[dict]:
    """Read ONLY brain entries from config/tested-pulls.json (strictly read-only).

    Rows marked `"extra": true` are exposed only when CRISSA_BRAIN_ROWS_EXTRA is enabled
    (or `include_extra=True` for collision/protection guards).
    """
    tp = tested_pulls_path(path, env)
    if not tp.is_file():
        return []
    try:
        doc = json.loads(tp.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    pulls = doc.get("pulls") if isinstance(doc, dict) else []
    if not isinstance(pulls, list):
        return []
    show_extra = include_extra or _extra_rows_on(env)
    out: list[dict] = []
    for row in pulls:
        if not isinstance(row, dict) or row.get("kind") != "brain":
            continue
        if row.get("extra") and not show_extra:
            continue
        eid = str(row.get("id") or "").strip()
        if not eid:
            continue
        files = row.get("files") if isinstance(row.get("files"), list) else []
        size_bytes = sum(int(f.get("size") or 0) for f in files if isinstance(f, dict))
        if size_bytes <= 0:
            try:
                size_bytes = int(float(row.get("need_gb") or 0) * GB)
            except (TypeError, ValueError):
                size_bytes = 0
        use_res = bool(row.get("use_restriction", False))
        licence = str(row.get("license") or row.get("licence") or "").strip()
        out.append({
            "id": eid,
            "label": str(row.get("label") or eid),
            "repo": str(row.get("repo") or ""),
            "revision": str(row.get("revision") or ""),
            "local_path": "",
            "engine": "",
            "engine_image_digest": "",
            "flags": {},
            "licence": licence,
            "use_restriction": use_res,
            "use_restriction_accepted": not use_res,
            "status": "tested-default",
            "test_summary": str((row.get("proven_for") or {}).get("summary") or row.get("notes") or "")[:400],
            "size_bytes": size_bytes,
            "size_gb": round(size_bytes / GB, 1),
            "read_only": True,
            "source": "tested-pulls.json",
        })
    return out


def load_registry(home=None) -> dict:
    """Load <state home>/models-registry.json safely without modifying it."""
    h = _home(home)
    p = registry_path(h)
    empty = {"version": SCHEMA_VERSION, "entries": [], "updated_at": ""}
    if not p.is_file() or p.is_symlink():
        return empty
    try:
        raw = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return empty
    if not isinstance(raw, dict):
        return empty
    rows = raw.get("entries") if isinstance(raw.get("entries"), list) else []
    clean: list[dict] = []
    for row in rows:
        if isinstance(row, dict):
            try:
                clean.append(validate_entry(row))
            except ValueError:
                continue
    return {
        "version": int(raw.get("version") or SCHEMA_VERSION),
        "entries": clean,
        "updated_at": str(raw.get("updated_at") or ""),
    }


def _save_registry(entries: list[dict], home=None) -> dict:
    h = _home(home)
    p = registry_path(h)
    _ensure_regular_target(p, h)
    backup = _dated_backup(p)
    doc = {
        "version": SCHEMA_VERSION,
        "entries": entries,
        "updated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    }
    raw_bytes = (json.dumps(doc, indent=2, sort_keys=True) + "\n").encode("utf-8")
    _atomic_write_bytes(p, raw_bytes, mode=0o600)
    return {"path": str(p), "backup": backup, "updated_at": doc["updated_at"]}


def merged_view(home=None, env=None, *, tested_path=None, active_id: str | None = None,
                active_path: str | None = None, active_paths: list[str] | set[str] | tuple[str, ...] | None = None) -> dict:
    """Merge read-only config/tested-pulls.json brain entries with user models-registry.json entries.

    When CRISSA_MODELS_REGISTRY is off, models-registry.json is NOT read or touched.
    """
    e = os.environ if env is None else env
    reg_on = on(e)
    defaults = load_tested_defaults(tested_path, e)
    mroot = models_root(home, e)
    act_res_list: list[Path] = []
    raw_active = list(active_paths or ())
    if active_path:
        raw_active.append(active_path)
    for ap in raw_active:
        if not ap:
            continue
        try:
            act_res_list.append(Path(ap).expanduser().resolve(strict=False))
        except (OSError, ValueError):
            continue

    entries: list[dict] = []
    for d in defaults:
        item = dict(d)
        item["active"] = bool(active_id and item["id"] == active_id)
        item["promoted"] = False
        item["promoted_at"] = ""
        entries.append(item)

    if reg_on:
        user_doc = load_registry(home)
        for u in user_doc["entries"]:
            safe_lp = _sanitize_local_path(u.get("local_path") or "", mroot)
            sz = int(u.get("size_bytes") or 0)
            if sz <= 0 and u.get("local_path"):
                try:
                    lp_res = _resolve_within_models_root(u["local_path"], mroot, strict=True)
                    sz = _dir_size_bytes(lp_res)
                except ValueError:
                    sz = 0
            is_act = bool(active_id and u["id"] == active_id)
            if not is_act and act_res_list and u.get("local_path"):
                try:
                    u_res = _resolve_within_models_root(u["local_path"], mroot, strict=False)
                    if any(ar == u_res for ar in act_res_list):
                        is_act = True
                except ValueError:
                    pass
            entries.append({
                "id": u["id"],
                "label": u["id"],
                "repo": u["repo"],
                "revision": u["revision"],
                "local_path": safe_lp,
                "engine": u["engine"],
                "engine_image_digest": u["engine_image_digest"],
                "flags": dict(u["flags"]),
                "licence": u["licence"],
                "use_restriction": bool(u.get("use_restriction", False)),
                "use_restriction_accepted": bool(u["use_restriction_accepted"]),
                "status": u["status"],
                "promoted": bool(u.get("promoted", False)),
                "promoted_at": str(u.get("promoted_at") or ""),
                "test_summary": u["test_summary"],
                "size_bytes": sz,
                "size_gb": round(sz / GB, 2),
                "read_only": False,
                "active": is_act,
                "source": REGISTRY_FILE,
            })

    return {
        "ok": True,
        "registry_on": reg_on,
        "models_root_configured": bool(str(e.get("CRISSA_MODELS_ROOT") or "").strip()),
        "entries": entries,
        "counts": {
            "total": len(entries),
            "tested_default": sum(1 for x in entries if x["status"] == "tested-default"),
            "verified": sum(1 for x in entries if x["status"] == "verified"),
            "candidate": sum(1 for x in entries if x["status"] == "candidate"),
            "failed": sum(1 for x in entries if x["status"] == "failed"),
            "retired": sum(1 for x in entries if x["status"] == "retired"),
        },
    }


# ---- inspect & gate (zero download) ----------------------------------------------------------------------------------
def _default_disk(path: Path) -> tuple[float, int]:
    p = Path(path)
    while not p.exists() and p != p.parent:
        p = p.parent
    usage = shutil.disk_usage(p)
    used_pct = round(100.0 * usage.used / usage.total, 2) if usage.total else 100.0
    return used_pct, int(usage.free)


def inspect_candidate(
    repo: str,
    revision: str,
    *,
    need_gb: float = 0.0,
    margin_gb: float = DEFAULT_MARGIN_GB,
    size_bytes: int | None = None,
    licence: str = "",
    use_restriction: bool = False,
    use_restriction_accepted: bool = False,
    home=None,
    env=None,
    disk_fn: Callable[[Path], tuple[float, int]] | None = None,
    metadata_fn: Callable[[str, str], dict] | None = None,
) -> dict:
    """Inspect a candidate model's metadata, licence tick, and disk floor. NEVER downloads anything."""
    clean_repo = validate_repo(repo)
    clean_rev = validate_revision(revision)

    meta: dict = {}
    if metadata_fn is not None:
        raw_meta = metadata_fn(clean_repo, clean_rev)
        if isinstance(raw_meta, dict):
            meta = raw_meta

    eff_licence = str(licence or meta.get("licence") or meta.get("license") or "").strip()
    eff_use_res = bool(use_restriction or meta.get("use_restriction", False))
    eff_accepted = bool(use_restriction_accepted)

    eff_size_bytes = size_bytes if size_bytes is not None else meta.get("size_bytes")
    try:
        eff_need_gb = float(need_gb if need_gb else (meta.get("need_gb") or 0.0))
    except (TypeError, ValueError):
        raise ValueError("need_gb must be a finite non-negative number.")
    if not math.isfinite(eff_need_gb) or eff_need_gb < 0:
        raise ValueError("need_gb must be a finite non-negative number.")
    if eff_need_gb <= 0 and eff_size_bytes is not None:
        eff_need_gb = round(float(eff_size_bytes) / GB, 2)
    try:
        eff_margin_gb = float(margin_gb)
    except (TypeError, ValueError):
        raise ValueError("margin_gb must be a finite non-negative number.")
    if not math.isfinite(eff_margin_gb) or eff_margin_gb < 0:
        raise ValueError("margin_gb must be a finite non-negative number.")

    mroot = models_root(home, env)
    fn = disk_fn if disk_fn is not None else _default_disk
    used_pct, free_bytes = fn(mroot)
    free_gb = round(float(free_bytes) / GB, 2)
    used_pct_f = float(used_pct)

    blockers: list[str] = []
    if used_pct_f >= DISK_LIMIT_PCT:
        blockers.append("Disk usage %.1f%% is at or above the %d%% limit." % (used_pct_f, DISK_LIMIT_PCT))
    if free_gb <= DISK_FREE_FLOOR_GB:
        blockers.append("Free disk %.1f GB must stay above %.0f GB." % (free_gb, DISK_FREE_FLOOR_GB))
    required_gb = round(eff_need_gb + eff_margin_gb, 2)
    if free_gb < required_gb:
        blockers.append("Free disk %.1f GB is below required %.1f GB (%.1f GB + %.1f GB margin)." % (
            free_gb, required_gb, eff_need_gb, eff_margin_gb,
        ))
    if not eff_licence:
        blockers.append("Model licence is missing; inspect the model card and LICENSE before pulling.")
    if eff_use_res and not eff_accepted:
        blockers.append("Licence carries a use restriction; explicit acceptance tick is required before pulling.")

    return {
        "ok": len(blockers) == 0,
        "can_pull": len(blockers) == 0,
        "downloaded": False,
        "repo": clean_repo,
        "revision": clean_rev,
        "licence": eff_licence,
        "use_restriction": eff_use_res,
        "use_restriction_accepted": eff_accepted,
        "need_gb": round(eff_need_gb, 2),
        "margin_gb": round(eff_margin_gb, 2),
        "required_gb": required_gb,
        "disk_used_pct": round(used_pct_f, 1),
        "free_gb": free_gb,
        "blockers": blockers,
    }


# ---- add / point -----------------------------------------------------------------------------------------------------
def add_entry(
    entry_id: str,
    repo: str,
    revision: str,
    local_path: str,
    engine: str,
    engine_image_digest: str,
    *,
    flags: dict | None = None,
    licence: str = "",
    use_restriction: bool = False,
    use_restriction_accepted: bool = False,
    size_bytes: int | None = None,
    allow_update: bool = False,
    home=None,
    env=None,
    tested_path=None,
) -> dict:
    """Register a 'candidate' model entry at pinned revision, engine, digest, and validated flags."""
    eid = validate_slug(entry_id)
    if not isinstance(use_restriction, bool):
        raise ValueError("use_restriction must be a boolean.")
    if not isinstance(use_restriction_accepted, bool):
        raise ValueError("use_restriction_accepted must be a boolean.")
    if size_bytes is not None and (isinstance(size_bytes, bool) or not isinstance(size_bytes, int)):
        raise ValueError("size_bytes must be a non-negative integer.")
    default_ids = {d["id"] for d in load_tested_defaults(tested_path, env, include_extra=True)}
    if eid in default_ids:
        raise ValueError("Refused: %r is a read-only tested-default entry." % eid)
    doc = load_registry(home)
    if any(x["id"] == eid for x in doc["entries"]) and allow_update is not True:
        raise ValueError("Model entry %r already exists; pass allow_update=True to update it." % eid)
    mroot = models_root(home, env)
    resolved_lp = _resolve_within_models_root(local_path, mroot, strict=False)
    computed_size = size_bytes if size_bytes is not None else _dir_size_bytes(resolved_lp)
    if computed_size < 0:
        raise ValueError("size_bytes must be non-negative.")

    entry = validate_entry({
        "id": eid,
        "repo": repo,
        "revision": revision,
        "local_path": str(resolved_lp),
        "engine": engine,
        "engine_image_digest": engine_image_digest,
        "flags": flags or {},
        "licence": licence,
        "use_restriction": use_restriction,
        "use_restriction_accepted": use_restriction_accepted,
        "status": "candidate",
        "promoted": False,
        "promoted_at": "",
        "test_summary": "",
        "size_bytes": computed_size,
    })

    entries = [x for x in doc["entries"] if x["id"] != eid]
    entries.append(entry)
    meta = _save_registry(entries, home)
    safe_entry = dict(entry, local_path=_sanitize_local_path(entry["local_path"], mroot),
                      size_gb=round(entry["size_bytes"] / GB, 2))
    return {"ok": True, "id": eid, "entry": safe_entry, "backup": meta["backup"]}


# ---- containerized test-first qualification --------------------------------------------------------------------------
def build_container_argv(
    entry: dict,
    *,
    port: int = 8001,
    flags_override: dict | None = None,
    network_mode: str = "none",
    internal_net: str = "crissa-no-egress",
    container_name: str | None = None,
) -> list[str]:
    """Build an argv-only docker command (:ro weights mount, no-egress or internal+loopback, zero shell)."""
    eid = validate_slug(entry.get("id"))
    eng = validate_engine(entry.get("engine"))
    digest = validate_image_digest(entry.get("engine_image_digest"))
    lp = str(entry.get("local_path") or "").strip()
    if not lp or SHELL_META_RE.search(lp) or "\x00" in lp or ":" in lp:
        raise ValueError("Invalid local_path for container mount.")
    pnum = int(port)
    if not (1024 <= pnum <= 65535):
        raise ValueError("Qualification port must be between 1024 and 65535.")
    nm = str(network_mode or "none").strip().lower()
    if nm not in ("none", "loopback"):
        raise ValueError("network_mode must be 'none' or 'loopback'.")
    cname = container_name or ("crissa-qualify-%s" % eid)
    if not re.match(r"^[a-zA-Z0-9][a-zA-Z0-9_.-]{0,127}$", cname):
        raise ValueError("Invalid container name.")

    merged_flags = bf.validate_flags(flags_override if flags_override is not None else (entry.get("flags") or {}))
    argv = ["docker", "run", "--rm", "--name", cname]
    if nm == "none":
        argv.extend(["--network", "none"])
    else:
        inet = str(internal_net or "").strip()
        if inet.lower() in DISALLOWED_LOOPBACK_NETS or not DOCKER_NET_RE.match(inet):
            raise ValueError("loopback mode requires an explicit internal no-egress Docker network name.")
        argv.extend(["--network", inet, "--publish", "127.0.0.1:%d:%d" % (pnum, pnum)])
    argv.extend(["-v", "%s:/model:ro" % lp])
    argv.append(digest)
    if eng == "vllm":
        argv.extend(["--model", "/model", "--port", str(pnum)])
    else:
        argv.extend(["--model-path", "/model", "--port", str(pnum)])
    argv.extend(bf.argv_flags_for("ops", eng, merged_flags))
    return argv


def _update_entry(entry_id: str, updater: Callable[[dict], dict], home=None) -> dict:
    doc = load_registry(home)
    found = False
    out_entry = None
    new_entries: list[dict] = []
    for row in doc["entries"]:
        if row["id"] == entry_id:
            found = True
            updated = validate_entry(updater(dict(row)))
            out_entry = updated
            new_entries.append(updated)
        else:
            new_entries.append(row)
    if not found or out_entry is None:
        raise ValueError("Model entry %r not found in user registry." % entry_id)
    _save_registry(new_entries, home)
    return out_entry


def _trigger_models_refresh(env=None, refresh_fn: Callable[[], object] | None = None) -> bool:
    if refresh_fn is not None:
        try:
            refresh_fn()
            return True
        except Exception:  # noqa: BLE001
            return False
    try:
        import crissa_panel_brain as pb  # noqa: PLC0415
        return bool(pb._trigger_knowledge_refresh("models", force=True, env=env))
    except Exception:  # noqa: BLE001
        return False


def qualify_entry(
    entry_id: str,
    *,
    home=None,
    env=None,
    max_retries: int = MAX_QUALIFY_RETRIES,
    network_mode: str = "none",
    internal_net: str = "crissa-no-egress",
    port: int = 8001,
    snapshot_fn: Callable[[], dict] | None = None,
    stop_candidate_fn: Callable[[str], object] | None = None,
    run_attempt_fn: Callable[[list[str], dict, dict, int], dict] | None = None,
    restore_fn: Callable[[dict], object] | None = None,
    verify_restored_fn: Callable[[dict], bool] | None = None,
    adjust_flags_fn: Callable[..., dict | None] | None = None,
    refresh_fn: Callable[[], object] | None = None,
) -> dict:
    """Supervisor-driven containerized test-first qualification with bounded retries and fail-closed rollback."""
    eid = validate_slug(entry_id)
    doc = load_registry(home)
    entry = next((r for r in doc["entries"] if r["id"] == eid), None)
    if entry is None:
        raise ValueError("Model entry %r not found in user registry (tested-default entries cannot be re-qualified)." % eid)
    mroot = models_root(home, env)
    mount_entry = dict(entry)
    if entry.get("local_path"):
        resolved_lp = _resolve_within_models_root(entry["local_path"], mroot, strict=False)
        mount_entry["local_path"] = str(resolved_lp)

    # Non-destructive when no container runner is configured: leave status and registry untouched.
    if run_attempt_fn is None:
        return {
            "ok": False,
            "id": eid,
            "status": entry["status"],
            "rolled_back": False,
            "attempts": 0,
            "attempt_log": [],
            "error": "Qualification runner is not configured; no container was started.",
            "test_summary": entry.get("test_summary") or "",
        }

    try:
        cap_retries = min(max(int(max_retries), 1), MAX_QUALIFY_RETRIES)
    except (TypeError, ValueError):
        cap_retries = MAX_QUALIFY_RETRIES

    cname = "crissa-qualify-%s" % eid
    snap: dict = {}
    if snapshot_fn is not None:
        snap = dict(snapshot_fn() or {})
    else:
        snap = {"ops_snapshot": "none", "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}

    def _stop_candidate() -> None:
        if stop_candidate_fn is not None:
            try:
                stop_candidate_fn(cname)
            except Exception:  # noqa: BLE001
                pass

    def _restore_and_verify() -> bool:
        if restore_fn is not None:
            try:
                restore_fn(snap)
            except Exception:  # noqa: BLE001
                return False
        if verify_restored_fn is not None:
            try:
                return bool(verify_restored_fn(snap))
            except Exception:  # noqa: BLE001
                return False
        return restore_fn is not None

    cur_flags = dict(entry.get("flags") or {})
    attempt_log: list[dict] = []
    last_error = ""
    last_argv: list[str] = []

    try:
        for attempt in range(1, cap_retries + 1):
            last_argv = build_container_argv(
                mount_entry, port=port, flags_override=cur_flags,
                network_mode=network_mode, internal_net=internal_net, container_name=cname,
            )
            res = run_attempt_fn(list(last_argv), dict(mount_entry), dict(cur_flags), attempt)
            if not isinstance(res, dict):
                res = {"ok": bool(res), "error": "invalid runner result"}
            if res.get("ok"):
                summary = str(res.get("summary") or ("Passed qualification on attempt %d." % attempt))[:2000]
                attempt_log.append({"attempt": attempt, "ok": True, "flags": dict(cur_flags), "summary": summary})
                _stop_candidate()
                recovered = _restore_and_verify()
                if not recovered and (verify_restored_fn is not None or restore_fn is not None):
                    err = "Qualification passed, but previous Ops brain failed recovery verification."
                    return {
                        "ok": False,
                        "id": eid,
                        "status": entry["status"],
                        "rolled_back": True,
                        "rollback_recovered": False,
                        "restored": False,
                        "attempts": attempt,
                        "attempt_log": attempt_log,
                        "argv": list(last_argv),
                        "error": err,
                        "test_summary": entry.get("test_summary") or "",
                        "refresh_triggered": False,
                    }
                updated = _update_entry(
                    eid,
                    lambda r: dict(r, status="verified", flags=dict(cur_flags), test_summary=summary),
                    home,
                )
                refresh_ok = _trigger_models_refresh(env=env, refresh_fn=refresh_fn)
                return {
                    "ok": True,
                    "id": eid,
                    "status": "verified",
                    "attempts": attempt,
                    "attempt_log": attempt_log,
                    "argv": list(last_argv),
                    "test_summary": updated["test_summary"],
                    "flags": dict(updated["flags"]),
                    "restored": recovered,
                    "refresh_triggered": refresh_ok,
                }

            last_error = str(res.get("error") or res.get("stderr") or "qualification failed")[:500]
            retryable = bool(res.get("retryable", True))
            attempt_log.append({"attempt": attempt, "ok": False, "flags": dict(cur_flags), "error": last_error})
            _stop_candidate()

            if attempt >= cap_retries or not retryable or adjust_flags_fn is None:
                break

            proposed = adjust_flags_fn(
                stderr=str(res.get("stderr") or last_error),
                flags=dict(cur_flags),
                entry=dict(entry),
                attempt=attempt,
            )
            if not isinstance(proposed, dict) or not proposed:
                break
            try:
                clean_patch = bf.validate_flags(proposed)
            except ValueError as exc:
                last_error = "Rejected flag adjustment: %s" % exc
                attempt_log[-1]["adjustment_rejected"] = str(exc)
                break
            cur_flags = dict(cur_flags, **clean_patch)
    except Exception as exc:  # noqa: BLE001 - deterministic fail-closed rollback on any error
        last_error = "%s: %s" % (type(exc).__name__, str(exc)[:300])
        attempt_log.append({"attempt": len(attempt_log) + 1, "ok": False, "error": last_error})

    _stop_candidate()
    recovered = _restore_and_verify()
    summary = ("Failed after %d attempt(s): %s" % (len(attempt_log), last_error))[:2000]
    _update_entry(eid, lambda r: dict(r, status="failed", test_summary=summary), home)
    return {
        "ok": False,
        "id": eid,
        "status": "failed",
        "rolled_back": True,
        "rollback_recovered": recovered,
        "attempts": len(attempt_log),
        "attempt_log": attempt_log,
        "argv": list(last_argv),
        "error": last_error,
        "test_summary": summary,
    }


# ---- promote / replace / retire / delete -----------------------------------------------------------------------------
def promote_entry(
    entry_id: str,
    *,
    replace_id: str | None = None,
    home=None,
    env=None,
    tested_path=None,
    refresh_fn: Callable[[], object] | None = None,
) -> dict:
    """Promote a 'verified' entry, persisting promoted=True and triggering models README refresh."""
    eid = validate_slug(entry_id)
    doc = load_registry(home)
    target = next((r for r in doc["entries"] if r["id"] == eid), None)
    if target is None:
        raise ValueError("Model entry %r not found in user registry." % eid)
    if target["status"] != "verified":
        raise ValueError("Only 'verified' entries may be promoted (entry %r is %r)." % (eid, target["status"]))

    replaced = ""
    rid = ""
    if replace_id:
        rid = validate_slug(replace_id)
        default_ids = {d["id"] for d in load_tested_defaults(tested_path, env, include_extra=True)}
        if rid in default_ids:
            raise ValueError("Refused: cannot retire read-only tested-default entry %r." % rid)
        if rid == eid:
            raise ValueError("replace_id cannot equal entry_id.")
        if not any(r["id"] == rid for r in doc["entries"]):
            raise ValueError("Replacement target %r not found in user registry." % rid)
        replaced = rid

    now_iso = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    new_entries: list[dict] = []
    for row in doc["entries"]:
        if row["id"] == eid:
            new_entries.append(dict(row, promoted=True, promoted_at=now_iso))
        elif rid and row["id"] == rid:
            new_entries.append(dict(row, status="retired", promoted=False, promoted_at=""))
        else:
            new_entries.append(dict(row, promoted=False, promoted_at=""))
    _save_registry(new_entries, home)
    refresh_ok = _trigger_models_refresh(env=env, refresh_fn=refresh_fn)
    return {
        "ok": True,
        "id": eid,
        "promoted": eid,
        "promoted_at": now_iso,
        "replaced": replaced,
        "status": "verified",
        "refresh_triggered": refresh_ok,
    }


def retire_entry(entry_id: str, *, home=None, env=None, tested_path=None) -> dict:
    """Mark a user registry entry as 'retired'. Never deletes weight files."""
    eid = validate_slug(entry_id)
    default_ids = {d["id"] for d in load_tested_defaults(tested_path, env, include_extra=True)}
    if eid in default_ids:
        raise ValueError("Refused: cannot retire read-only tested-default entry %r." % eid)
    updated = _update_entry(eid, lambda r: dict(r, status="retired", promoted=False, promoted_at=""), home)
    return {"ok": True, "id": eid, "status": updated["status"], "files_deleted": False}


def delete_entry(
    entry_id: str,
    *,
    confirm_delete: bool = False,
    confirm_id: str = "",
    home=None,
    env=None,
    tested_path=None,
    active_id: str | None = None,
    active_path: str | None = None,
    active_paths: list[str] | set[str] | tuple[str, ...] | None = None,
) -> dict:
    """Delete a user registry entry and its local weights ONLY after strict confirmation & containment checks."""
    eid = validate_slug(entry_id)
    if confirm_delete is not True or confirm_id != eid:
        raise ValueError("Delete requires confirm_delete=True and confirm_id matching %r." % eid)

    default_ids = {d["id"] for d in load_tested_defaults(tested_path, env, include_extra=True)}
    if eid in default_ids:
        raise ValueError("Refused: cannot delete read-only tested-default entry %r." % eid)

    doc = load_registry(home)
    target = next((r for r in doc["entries"] if r["id"] == eid), None)
    if target is None:
        raise ValueError("Model entry %r not found in user registry." % eid)

    if active_id and active_id == eid:
        raise ValueError("Refused: cannot delete active serving model %r." % eid)

    mroot = models_root(home, env)
    freed_bytes = 0
    lp_raw = str(target.get("local_path") or "").strip()
    if lp_raw:
        lp_res = _resolve_within_models_root(lp_raw, mroot, strict=False)
        all_active = list(active_paths or ())
        if active_path:
            all_active.append(active_path)
        for ap in all_active:
            if not ap:
                continue
            try:
                act_res = Path(ap).expanduser().resolve(strict=False)
                if act_res == lp_res or act_res.is_relative_to(lp_res) or lp_res.is_relative_to(act_res):
                    raise ValueError("Refused: cannot delete active serving model directory for %r." % eid)
            except (OSError, ValueError) as exc:
                if "active serving" in str(exc):
                    raise
        if lp_res.exists() or lp_res.is_symlink():
            lp_strict = _resolve_within_models_root(lp_raw, mroot, strict=True)
            freed_bytes = _dir_size_bytes(lp_strict)
            if lp_strict.is_dir():
                shutil.rmtree(lp_strict)
            else:
                lp_strict.unlink()

    remaining = [r for r in doc["entries"] if r["id"] != eid]
    _save_registry(remaining, home)
    return {
        "ok": True,
        "id": eid,
        "deleted": True,
        "freed_bytes": freed_bytes,
        "freed_gb": round(freed_bytes / GB, 3),
    }
