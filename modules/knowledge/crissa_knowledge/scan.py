"""The User's own files, after the scan they approve (Setup's Your files; scripts/crissa-knowledge.py scan --approve).

What is read: the folders they ticked (Documents and Desktop by default), text files only (TEXT_EXT), each at most
MAX_FILE, at most MAX_FILES in a scan, plus one row per folder (its name and what is in it) so a folder is found by
what it holds. What is never read: anything hidden (a name starting with "."), the secret-looking (SECRET_NAMES: .env
files, keys and certificates, key rings, password stores, credentials, tokens), a file whose first bytes look like key
material or an API token (SECRET_TEXT), browser profiles, package caches. Nothing is copied: the index keeps the text
of the chunks and the path. A folder outside the person's home is refused unless they named it themselves.
"""
from __future__ import annotations

import json
import os
import re
import time
from pathlib import Path

from . import paths

DEFAULT_FOLDERS = ("Documents", "Desktop")
DEFAULT_EVERY_DAYS = 7
TEXT_EXT = {".md", ".markdown", ".txt", ".text", ".rst", ".org", ".tex", ".csv", ".tsv", ".json", ".yaml", ".yml",
            ".toml", ".ini", ".cfg", ".html", ".htm", ".xml", ".py", ".js", ".ts", ".sh", ".sql", ".r", ".ipynb"}
MAX_FILE = 2 * 1024 * 1024
MAX_FILES = 5000
MAX_TOTAL = 200 * 1024 * 1024
MAX_FOLDERS = 2000
MAX_NAMES = 80
SKIP_DIRS = {".git", "node_modules", "__pycache__", ".venv", "venv", "env", ".cache", ".thumbnails", "Library",
             "snap", ".local", ".config", ".mozilla", ".thunderbird", "BraveSoftware", "google-chrome", "chromium",
             ".ssh", ".gnupg", ".password-store", ".aws", ".azure", ".kube", ".docker", "site-packages", "dist",
             "build", "target", ".Trash", "Trash"}
SECRET_NAMES = re.compile(
    r"(^|[/\\])([^/]*\.env(\.[^/]*)?|\.netrc|\.pgpass|\.git-credentials|credentials(\.[a-z]+)?|id_(rsa|dsa|ecdsa|ed25519)[^/]*|"
    r"known_hosts|authorized_keys|.*\.(pem|key|p12|pfx|kdbx?|asc|gpg|pgp|keychain|jks|keystore|crt|cer|der)|"
    r".*(secret|password|passwd|token|apikey|api_key|private[_-]?key|wallet)[^/]*)$", re.I)
# (build 25) sign-in recovery: recovery / backup codes and anything named for MFA, 2FA, OTP or TOTP, file or folder, by its
# own name (github-recovery-codes.txt, Backup-codes-x.txt, a folder named MFA). A folder whose name looks secret is not
# walked and not listed in its parent's row.
SECRET_WORDS = re.compile(r"(recovery|backup)[ _.-]?codes?|(?<![a-z0-9])(mfa|2fa|otp|totp)(?![a-z0-9])", re.I)
SECRET_TEXT = re.compile(
    r"-----BEGIN [A-Z ]*PRIVATE KEY-----|AKIA[0-9A-Z]{16}|\bsk-[A-Za-z0-9_-]{20,}|\bghp_[A-Za-z0-9]{30,}|"
    r"\bxox[abp]-[A-Za-z0-9-]{10,}|\bAIza[0-9A-Za-z_-]{30,}|\beyJ[A-Za-z0-9_-]{20,}\.[A-Za-z0-9_-]{20,}\.")
SECRET_HEAD = 64 * 1024


def approval(home: Path | None = None) -> dict:
    """<state home>/knowledge/scan.json: {"approved", "folders", "every_days", "approved_at", "last_scan"}; absent = not
    approved, nothing is read."""
    p = (Path(home) / "knowledge" / "scan.json") if home else paths.scan_path()
    try:
        d = json.loads(p.read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def default_folders(user_home: Path | None = None) -> list[str]:
    h = Path(user_home or Path.home())
    return [str(h / n) for n in DEFAULT_FOLDERS if (h / n).is_dir()] or [str(h / n) for n in DEFAULT_FOLDERS]


def approve(folders, every_days: int | None = None, *, approved: bool = True, home: Path | None = None,
            user_home: Path | None = None) -> dict:
    """Write the approval. Folders are kept as given (expanded), each must exist and be a directory; a folder outside
    the person's home is kept only when they named it (it is in `folders`, so it is theirs)."""
    p = (Path(home) / "knowledge" / "scan.json") if home else paths.scan_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    keep: list[str] = []
    for f in folders or []:
        d = Path(os.path.expanduser(str(f)))
        if d.is_dir():
            keep.append(str(d))
    old = approval(home)
    if folders and not keep and approved:
        # named folders, none of them a directory here: nothing is written, the caller says so
        return {"approved": False, "folders": [], "why": "none of the named folders exists on this computer",
                "every_days": int(every_days if every_days is not None else (old.get("every_days") or DEFAULT_EVERY_DAYS))}
    rec = {"approved": bool(approved), "folders": keep or (old.get("folders") or default_folders(user_home)),
           "every_days": int(every_days if every_days is not None else (old.get("every_days") or DEFAULT_EVERY_DAYS)),
           "approved_at": time.strftime("%Y-%m-%dT%H:%M:%S") if approved else old.get("approved_at"),
           "last_scan": old.get("last_scan")}
    p.write_text(json.dumps(rec, indent=1) + "\n", encoding="utf-8")
    return rec


def secret_name(path: str) -> bool:
    base = re.split(r"[/\\]", str(path).rstrip("/\\"))[-1]
    return bool(SECRET_NAMES.search(str(path)) or SECRET_WORDS.search(base))


def secret_text(head: bytes) -> bool:
    try:
        s = head.decode("utf-8", "replace")
    except Exception:  # noqa: BLE001
        return True
    return bool(SECRET_TEXT.search(s))


def hidden(p: Path, root: Path) -> bool:
    try:
        rel = p.relative_to(root)
    except ValueError:
        rel = p
    return any(part.startswith(".") for part in rel.parts)


def folder_text(d: Path) -> str:
    try:
        names = sorted(x.name for x in d.iterdir() if not x.name.startswith(".") and not secret_name(x.name))
    except OSError:
        names = []
    shown = names[:MAX_NAMES]
    more = " (and %d more)" % (len(names) - len(shown)) if len(names) > len(shown) else ""
    return "folder %s\nholds: %s%s" % (d, ", ".join(shown) or "nothing", more)


def iter_docs(folders, stats: dict | None = None):
    """Yield {"ref", "title", "mtime", "text"} for every text file the rules allow, and one row per folder."""
    st = stats if stats is not None else {}
    for k in ("files", "folders", "skipped_hidden", "skipped_secret", "skipped_big", "skipped_kind", "unreadable"):
        st.setdefault(k, 0)
    total = 0
    for root in folders or []:
        root = Path(os.path.expanduser(str(root)))
        if not root.is_dir():
            continue
        for dp, dns, fns in os.walk(root):
            d = Path(dp)
            secret_dirs = [x for x in dns if x not in SKIP_DIRS and not x.startswith(".") and secret_name(x)]
            st["skipped_secret"] += len(secret_dirs)
            dns[:] = sorted(x for x in dns if x not in SKIP_DIRS and not x.startswith(".") and x not in secret_dirs)
            if st["folders"] < MAX_FOLDERS:
                st["folders"] += 1
                try:
                    mt = d.stat().st_mtime
                except OSError:
                    mt = 0.0
                yield {"ref": "folder:" + str(d), "title": d.name or str(d), "mtime": mt, "text": folder_text(d)}
            for fn in sorted(fns):
                p = d / fn
                if fn.startswith("."):
                    st["skipped_hidden"] += 1
                    continue
                if secret_name(str(p)):
                    st["skipped_secret"] += 1
                    continue
                if p.suffix.lower() not in TEXT_EXT:
                    st["skipped_kind"] += 1
                    continue
                try:
                    s = p.stat()
                except OSError:
                    st["unreadable"] += 1
                    continue
                if s.st_size == 0 or s.st_size > MAX_FILE or total + s.st_size > MAX_TOTAL:
                    st["skipped_big"] += 1
                    continue
                try:
                    with open(p, "rb") as f:
                        head = f.read(SECRET_HEAD)
                        rest = f.read()
                except OSError:
                    st["unreadable"] += 1
                    continue
                if secret_text(head):
                    st["skipped_secret"] += 1
                    continue
                total += s.st_size
                st["files"] += 1
                yield {"ref": str(p), "title": fn, "mtime": s.st_mtime,
                       "text": (head + rest).decode("utf-8", "replace")}
                if st["files"] >= MAX_FILES:
                    return
