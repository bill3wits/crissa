"""Download Crissa Tools or Krew from its public repo, from the Control Panel, with no command line.

Two packs only. The button asks GitHub for the latest release, saves it under <home>/packs/<id>/<tag>, and writes
<home>/packs/<id>/install.json. It starts nothing. A release with no uploaded file uses that tag's source archive.
A repo that is not public yet is reported and nothing is written.

The disk gate is the kit updater's: a download that would leave the disk at or over 89% is refused before any byte
is kept (lib/crissa_update.py DISK_LIMIT_PCT).
"""
from __future__ import annotations

import io
import json
import os
import re
import shutil
import tarfile
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

DISK_LIMIT_PCT = 89
CAP = 2 * (1 << 30)
HOSTS = {
    "api.github.com",
    "github.com",
    "codeload.github.com",
    "objects.githubusercontent.com",
    "release-assets.githubusercontent.com",
}
# id -> (tab is in the panel file; the repo name is fixed here and its owner comes from config/knowledge-release.json
# or CRISSA_PACK_OWNER so no personal handle is hard-coded in source and a request cannot name another URL)
PACKS = {
    "tools": {"title": "Crissa Tools", "name": "crissa-tools"},
    "krew": {"title": "Krew", "name": "krew"},
}
_SAFE_SEG = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,99}$")
UA = "crissa-panel"


def _github_slug(url: str) -> tuple[str, str]:
    """Extract (owner, repo) from a https://github.com/<owner>/<repo> URL, or ('', '')."""
    p = urllib.parse.urlsplit(str(url or "").strip())
    if p.scheme != "https" or (p.hostname or "").lower() != "github.com":
        return "", ""
    parts = [s for s in p.path.strip("/").split("/") if s]
    if len(parts) < 2:
        return "", ""
    owner, name = parts[0], parts[1][:-4] if parts[1].endswith(".git") else parts[1]
    if not (_SAFE_SEG.match(owner) and _SAFE_SEG.match(name)):
        return "", ""
    return owner, name


def repo_for(pack_id: str, *, root=None, env=None) -> str:
    """Resolve '<owner>/<repo>' for a known pack from env or <root>/config/knowledge-release.json. '' if unconfigured."""
    spec = PACKS.get(str(pack_id or ""))
    if spec is None:
        return ""
    e = os.environ if env is None else env
    owner = str(e.get("CRISSA_PACK_OWNER") or e.get("CRISSA_PACK_OWNER") or "").strip().strip("/")
    if owner and _SAFE_SEG.match(owner):
        return "%s/%s" % (owner, spec["name"])
    base = Path(root) if root else Path(__file__).resolve().parents[1]
    rel_file = base / "config" / "knowledge-release.json"
    try:
        data = json.loads(rel_file.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return ""
    repos = data.get("repos") if isinstance(data, dict) else None
    if not isinstance(repos, dict):
        return ""
    direct = _github_slug(repos.get(pack_id) or "")
    if direct[0] and direct[1]:
        return "%s/%s" % direct
    for key in ("crissa", "krew", "tools"):
        o, _ = _github_slug(repos.get(key) or "")
        if o:
            return "%s/%s" % (o, spec["name"])
    return ""


def _disk(path: Path) -> tuple[int, int]:
    u = shutil.disk_usage(path)
    return u.used, u.total


def _room(path: Path, disk) -> tuple[int, int]:
    """(percent used now, bytes that may still be written without reaching the gate)."""
    used, total = disk(path)
    pct = int(used * 100 / max(1, total))
    room = int(total * DISK_LIMIT_PCT / 100) - used
    return pct, max(0, room)


def _host(url: str) -> str:
    return urllib.parse.urlsplit(url).hostname or ""


def _open(url: str, opener, timeout=60):
    if _host(url) not in HOSTS:
        raise RuntimeError("that address is not the public repo")
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/vnd.github+json"})
    return opener(req, timeout=timeout)


def _release(repo: str, opener) -> dict:
    url = "https://api.github.com/repos/%s/releases/latest" % repo
    try:
        with _open(url, opener) as r:
            code = getattr(r, "status", None) or r.getcode()
            body = r.read()
    except urllib.error.HTTPError as e:
        code, body = e.code, e.read() if hasattr(e, "read") else b""
    if code == 404:
        return {}
    if code != 200:
        raise RuntimeError("the repo answered HTTP %s" % code)
    data = json.loads(body.decode("utf-8"))
    if not isinstance(data, dict) or not data.get("tag_name"):
        raise RuntimeError("the repo's latest release has no tag")
    return data


def _choose(data: dict, pack_id: str) -> tuple[str, str]:
    """(download url, kind). An uploaded .tar.gz wins. Otherwise the tag's source archive."""
    assets = [a for a in (data.get("assets") or []) if isinstance(a, dict)]
    tars = [a for a in assets if str(a.get("name") or "").endswith(".tar.gz") and not str(a.get("name")).endswith(".sha256")]
    named = [a for a in tars if pack_id in str(a.get("name") or "")]
    pick = (named or tars or [None])[0]
    if pick and pick.get("browser_download_url"):
        return str(pick["browser_download_url"]), "asset"
    src = str(data.get("tarball_url") or "")
    if not src:
        raise RuntimeError("the release %s has no file and no source archive" % data.get("tag_name"))
    return src, "source"


def _extract(blob: bytes, dest: Path) -> None:
    dest.mkdir(parents=True, exist_ok=True)
    with tarfile.open(fileobj=io.BytesIO(blob), mode="r:*") as tar:
        try:
            tar.extractall(dest, filter="data")
        except TypeError:
            for m in tar.getmembers():
                name = m.name
                if name.startswith("/") or ".." in Path(name).parts:
                    raise RuntimeError("the archive holds a path outside itself")
            tar.extractall(dest)


def fetch(pack_id: str, home, *, opener=None, disk=None, root=None, env=None) -> dict:
    """Download one pack into `home`. Idempotent for the same tag. Starts nothing."""
    opener = opener or urllib.request.urlopen
    disk = disk or _disk
    spec = PACKS.get(str(pack_id or ""))
    if spec is None:
        return {"ok": False, "error": "unknown pack", "starts": False}
    home = Path(home)
    title = spec["title"]
    repo = repo_for(pack_id, root=root, env=env)
    if not repo:
        return {"ok": False, "id": pack_id, "starts": False,
                "error": "%s has no public repo configured (config/knowledge-release.json)." % title}
    try:
        rel = _release(repo, opener)
    except (OSError, RuntimeError, ValueError, urllib.error.URLError) as e:
        return {"ok": False, "id": pack_id, "repo": repo, "starts": False,
                "error": "%s: %s" % (title, e)}
    if not rel:
        return {"ok": False, "id": pack_id, "repo": repo, "starts": False,
                "error": "%s is not a public release yet (%s)." % (title, repo)}
    tag = str(rel["tag_name"])
    root = home / "packs" / pack_id
    rec_path = root / "install.json"
    final = root / tag
    if rec_path.is_file() and final.is_dir():
        try:
            old = json.loads(rec_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            old = {}
        if old.get("tag") == tag:
            return {"ok": True, "id": pack_id, "repo": repo, "tag": tag, "created": False, "starts": False,
                    "record": "packs/%s/install.json" % pack_id,
                    "line": "%s %s is already in this install. Nothing was started." % (title, tag)}
    pct, room = _room(home if home.exists() else home.parent, disk)
    if pct >= DISK_LIMIT_PCT or room <= 0:
        return {"ok": False, "id": pack_id, "repo": repo, "tag": tag, "starts": False,
                "error": "the disk is at %d%%. A download waits until it is under %d%%." % (pct, DISK_LIMIT_PCT)}
    try:
        url, kind = _choose(rel, pack_id)
        with _open(url, opener) as r:
            code = getattr(r, "status", None) or r.getcode()
            if code != 200:
                raise RuntimeError("the file answered HTTP %s" % code)
            blob = r.read(min(CAP, room) + 1)
    except (OSError, RuntimeError, urllib.error.URLError) as e:
        return {"ok": False, "id": pack_id, "repo": repo, "tag": tag, "starts": False,
                "error": "%s: %s" % (title, e)}
    if len(blob) > min(CAP, room):
        return {"ok": False, "id": pack_id, "repo": repo, "tag": tag, "starts": False,
                "error": "%s is larger than the room under %d%%. Nothing was kept." % (title, DISK_LIMIT_PCT)}
    stage = root / (".incoming-" + tag.replace("/", "-"))
    if stage.exists():
        shutil.rmtree(stage)
    try:
        _extract(blob, stage)
        if final.exists():
            shutil.rmtree(final)
        stage.rename(final)
    except (OSError, tarfile.TarError, RuntimeError) as e:
        shutil.rmtree(stage, ignore_errors=True)
        return {"ok": False, "id": pack_id, "repo": repo, "tag": tag, "starts": False,
                "error": "%s did not unpack (%s). Nothing was kept." % (title, type(e).__name__)}
    record = {"ok": True, "id": pack_id, "repo": repo, "tag": tag, "kind": kind, "starts": False,
              "dir": "packs/%s/%s" % (pack_id, tag), "at": time.strftime("%Y-%m-%dT%H:%M:%S")}
    root.mkdir(parents=True, exist_ok=True)
    rec_path.write_text(json.dumps(record, indent=1) + "\n", encoding="utf-8")
    return dict(record, created=True, record="packs/%s/install.json" % pack_id,
                line="%s %s is in this install (%s). Nothing was started." % (title, tag, kind))
