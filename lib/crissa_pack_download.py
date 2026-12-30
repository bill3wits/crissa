"""Download a plug-in pack from its public repo, from the Control Panel, with no command line.

The packs on offer are the two this kit knows (the tools pack and Krew) and any other pack the kit's own pin file names
(config/knowledge-release.json `packs.<id>`; an id is lowercase letters, digits and dashes, 32 at most; a pin may carry
`title`, `repo` (the repo's name, never an address) and `kind`). A pack whose pin says "kind": "tools" gets the data-only
manifest install below; every other pack is code: unpacked, never run, its one command shown. A download is PINNED (b28): config/knowledge-release.json, written by the release build, names per pack
the TAG and the SHA256 of the release asset (`packs.<id>: {tag, asset, sha256}`). The button fetches that tag's asset (never
"latest", never the auto-generated source archive), checks the sha256 BEFORE unpacking, and refuses in one plain sentence on a
mismatch or when this kit has no pin. It saves under <home>/packs/<id>/<tag> and writes <home>/packs/<id>/install.json.
It starts nothing and runs nothing from the pack. The tools pack is DATA to the panel: only its modules/tools/<id>/tool.json
manifests are validated (the loader's own check) and copied into <home>/tools.d/<id>/tool.json, with the record
<home>/tools.d/.installed.json. Krew is code: it is unpacked and the one command a person runs is shown.
A repo that is not public yet is reported and nothing is written.

The disk gate is the kit updater's: a download that would leave the disk at or over 89% is refused before any byte
is kept (lib/crissa_update.py DISK_LIMIT_PCT).
"""
from __future__ import annotations

import hashlib
import io
import json
import os
import re
import shlex
import shutil
import sys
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
_PACK_ID = re.compile(r"^[a-z0-9][a-z0-9-]{0,31}$")
_SAFE_SEG = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,99}$")
UA = "crissa-panel"
MANIFEST_CAP = 64 * 1024                     # one tool.json is a few hundred bytes; more than this is not a manifest
_SAFE_ID = re.compile(r"^[a-z0-9][a-z0-9_-]{0,63}$")
_HEX64 = re.compile(r"^[0-9a-f]{64}$")
INSTALLED = ".installed.json"                # <home>/tools.d/.installed.json (read by tool_loader.pack_state)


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


def _release_file(root) -> dict:
    base = Path(root) if root else Path(__file__).resolve().parents[1]
    try:
        data = json.loads((base / "config" / "knowledge-release.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def spec_for(pack_id: str, *, root=None) -> dict | None:
    """{title, name (the repo's name), kind} of a pack this kit may download, or None. The two known ids carry today's
    titles and repo names even when the pin file says nothing about them; any other id must be a valid id AND have a pin
    entry in config/knowledge-release.json. The pin's title / repo / kind are plain words, checked here, never a URL."""
    pid = str(pack_id or "")
    if not _PACK_ID.match(pid):
        return None
    pins = _release_file(root).get("packs")
    pin = pins.get(pid) if isinstance(pins, dict) else None
    pin = pin if isinstance(pin, dict) else {}
    base = PACKS.get(pid)
    if base is None and not pin:
        return None
    title = str(pin.get("title") or "").strip()[:60] or (base or {}).get("title") or pid.replace("-", " ").title()
    name = str(pin.get("repo") or "").strip()
    name = name if _SAFE_SEG.match(name) else ((base or {}).get("name") or pid)
    kind = "tools" if (pin.get("kind") == "tools" or (base is not None and pid == "tools" and "kind" not in pin)) else "code"
    return {"title": title, "name": name, "kind": kind}


def offered(*, root=None) -> list:
    """[{id, title, name, kind}] of every pack the Download list may show: the two known, then each other valid pin."""
    out = [dict(id=i, **spec_for(i, root=root)) for i in PACKS]
    pins = _release_file(root).get("packs")
    for pid in sorted(pins) if isinstance(pins, dict) else []:
        if pid not in PACKS and spec_for(pid, root=root):
            out.append(dict(id=pid, **spec_for(pid, root=root)))
    return out


def repo_for(pack_id: str, *, root=None, env=None) -> str:
    """Resolve '<owner>/<repo>' for a known pack from env or <root>/config/knowledge-release.json. '' if unconfigured."""
    spec = spec_for(pack_id, root=root)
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
    for key in ("crissa", "krew", "tools", *sorted(repos)):
        o, _ = _github_slug(repos.get(key) or "")
        if o:
            return "%s/%s" % (o, spec["name"])
    return ""


def pin_for(pack_id: str, *, root=None) -> dict:
    """{tag, asset, sha256} the release build wrote for this pack in config/knowledge-release.json, or {} (no pin).
    The file may only name a tag, an asset file name and 64 hex digits; anything else is no pin. Never from the environment."""
    spec = spec_for(pack_id, root=root)
    if spec is None:
        return {}
    try:
        pin = ((_release_file(root).get("packs") or {}).get(pack_id) or {})
        pin = pin if isinstance(pin, dict) else {}
    except AttributeError:
        return {}
    tag, sha = str(pin.get("tag") or ""), str(pin.get("sha256") or "").lower()
    asset = str(pin.get("asset") or "") or "%s-%s.tar.gz" % (spec["name"], tag[1:] if tag[:1] in "vV" else tag)
    if not (_SAFE_SEG.match(tag) and _SAFE_SEG.match(asset) and asset.endswith(".tar.gz") and _HEX64.match(sha)):
        return {}
    return {"tag": tag, "asset": asset, "sha256": sha}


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


def _release(repo: str, opener, tag: str) -> dict:
    """The release of exactly this tag (the pin's), never the latest one."""
    url = "https://api.github.com/repos/%s/releases/tags/%s" % (repo, urllib.parse.quote(tag, safe=""))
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
    if not isinstance(data, dict) or data.get("tag_name") != tag:
        raise RuntimeError("the repo's release does not carry the pinned tag")
    return data


def _asset_url(data: dict, name: str) -> str:
    """The download address of the release file called exactly `name`. No other file, no source archive."""
    for a in data.get("assets") or []:
        if isinstance(a, dict) and a.get("name") == name and a.get("browser_download_url"):
            return str(a["browser_download_url"])
    raise RuntimeError("the release %s has no file called %s" % (data.get("tag_name"), name))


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


def _loader():
    """This kit's tool loader (its manifest check), or None. Imported for its check only; nothing of a pack is imported."""
    ear = str(Path(__file__).resolve().parents[1] / "modules" / "ear")
    added = ear not in sys.path
    if added:
        sys.path.insert(0, ear)
    try:
        from crissa_bridge import tool_loader
        return tool_loader
    except Exception:  # noqa: BLE001
        return None
    finally:
        if added and ear in sys.path:
            sys.path.remove(ear)


def _write_atomic(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(".%s.tmp-%d" % (path.name, os.getpid()))
    try:
        tmp.write_bytes(data)
        os.replace(tmp, path)
    finally:
        if tmp.exists():
            tmp.unlink()


def _pack_base(stage: Path) -> Path | None:
    """The folder holding modules/tools: the archive's root, or its one top folder."""
    for cand in [stage] + sorted(p for p in stage.iterdir() if p.is_dir() and not p.is_symlink()):
        if (cand / "modules" / "tools").is_dir():
            return cand
    return None


def install_manifests(stage: Path, home: Path, tag: str, sha: str, pack: str = "tools") -> dict:
    """DATA ONLY: copy each valid modules/tools/<id>/tool.json of the unpacked pack into <home>/tools.d/<id>/tool.json
    (atomic), skip any that fails the loader's own check with its reason, record what was installed, and drop the ids an
    older download of this pack installed that this one no longer has. Nothing in the pack is imported or run."""
    loader = _loader()
    if loader is None:
        return {"ids": [], "skipped": [], "error": "this install cannot check tool manifests, so none were copied"}
    base = _pack_base(stage)
    done, skipped = [], []
    if base is not None:
        tdir = base / "modules" / "tools"
        for d in sorted(p for p in tdir.iterdir() if p.is_dir() and not p.is_symlink()):
            f = d / "tool.json"
            if not f.is_file() or f.is_symlink():
                continue
            name = d.name
            if not _SAFE_ID.match(name):
                skipped.append({"id": name, "reason": "the folder name is not a safe name"})
                continue
            if f.stat().st_size > MANIFEST_CAP:
                skipped.append({"id": name, "reason": "tool.json is too large"})
                continue
            raw = f.read_bytes()
            try:
                why = loader.check_manifest(json.loads(raw.decode("utf-8")), name)
            except (ValueError, UnicodeDecodeError):
                why = "not plain JSON"
            if why:
                skipped.append({"id": name, "reason": why})
                continue
            _write_atomic(home / "tools.d" / name / "tool.json", raw)
            done.append(name)
    rec_path = home / "tools.d" / INSTALLED
    try:
        old = json.loads(rec_path.read_text(encoding="utf-8")).get("ids") or []
    except (OSError, ValueError, AttributeError):
        old = []
    for gone in old:
        if isinstance(gone, str) and _SAFE_ID.match(gone) and gone not in done:
            try:
                (home / "tools.d" / gone / "tool.json").unlink()
                (home / "tools.d" / gone).rmdir()
            except OSError:
                pass
    _write_atomic(rec_path, (json.dumps({"pack": pack, "ids": done, "tag": tag, "sha256": sha, "skipped": skipped,
                                         "at": time.strftime("%Y-%m-%dT%H:%M:%S")}, indent=1) + "\n").encode("utf-8"))
    return {"ids": done, "skipped": skipped}


def _installer(final: Path) -> str:
    """The command that installs an unpacked pack ('' if it names none). Shown to the person, never run.
    The shallowest install.sh wins ('bash <file>'); a pack with none but a scripts/krew-install.py (Krew's real first
    step) gets 'python3 <file> init'."""
    folders = [final] + sorted(p for p in final.iterdir() if p.is_dir() and not p.is_symlink())
    for cand in folders:
        if (cand / "install.sh").is_file():
            return "bash %s" % shlex.quote(str(cand / "install.sh"))
    for cand in folders:
        if (cand / "scripts" / "krew-install.py").is_file():
            return "python3 %s init" % shlex.quote(str(cand / "scripts" / "krew-install.py"))
    return ""


def fetch(pack_id: str, home, *, opener=None, disk=None, root=None, env=None) -> dict:
    """Download one pack into `home`, at the tag and sha256 this kit pins. Idempotent for the same tag. Starts nothing."""
    opener = opener or urllib.request.urlopen
    disk = disk or _disk
    spec = spec_for(pack_id, root=root)
    if spec is None:
        return {"ok": False, "error": "unknown pack", "starts": False}
    home = Path(home)
    title = spec["title"]
    import crissa_egress  # noqa: PLC0415
    _no = crissa_egress.refusal("https://api.github.com", "the %s download" % title, env=env)     # build 31: the one question, before the first byte
    if _no:
        return {"ok": False, "id": pack_id, "starts": False, "error": _no}
    repo = repo_for(pack_id, root=root, env=env)
    if not repo:
        return {"ok": False, "id": pack_id, "starts": False,
                "error": "%s has no public repo configured (config/knowledge-release.json)." % title}
    pin = pin_for(pack_id, root=root)
    if not pin:
        return {"ok": False, "id": pack_id, "repo": repo, "starts": False,
                "error": "This kit has no pinned %s release; nothing was downloaded." % title}
    tag, want = pin["tag"], pin["sha256"]
    proot = home / "packs" / pack_id
    rec_path = proot / "install.json"
    final = proot / tag
    if rec_path.is_file() and final.is_dir():
        try:
            old = json.loads(rec_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            old = {}
        if old.get("tag") == tag and old.get("sha256") == want:
            return {"ok": True, "id": pack_id, "repo": repo, "tag": tag, "created": False, "starts": False,
                    "record": "packs/%s/install.json" % pack_id,
                    "line": "%s %s is already in place. Nothing was changed or started." % (title, tag)}
    try:
        rel = _release(repo, opener, tag)
    except (OSError, RuntimeError, ValueError, urllib.error.URLError) as e:
        return {"ok": False, "id": pack_id, "repo": repo, "tag": tag, "starts": False, "error": "%s: %s" % (title, e)}
    if not rel:
        return {"ok": False, "id": pack_id, "repo": repo, "starts": False,
                "error": "%s %s is not a public release yet (%s)." % (title, tag, repo)}
    pct, room = _room(home if home.exists() else home.parent, disk)
    if pct >= DISK_LIMIT_PCT or room <= 0:
        return {"ok": False, "id": pack_id, "repo": repo, "tag": tag, "starts": False,
                "error": "the disk is at %d%%. A download waits until it is under %d%%." % (pct, DISK_LIMIT_PCT)}
    try:
        url = _asset_url(rel, pin["asset"])
        with _open(url, opener) as r:
            code = getattr(r, "status", None) or r.getcode()
            if code != 200:
                raise RuntimeError("the file answered HTTP %s" % code)
            blob = r.read(min(CAP, room) + 1)
    except (OSError, RuntimeError, urllib.error.URLError) as e:
        return {"ok": False, "id": pack_id, "repo": repo, "tag": tag, "starts": False, "error": "%s: %s" % (title, e)}
    if len(blob) > min(CAP, room):
        return {"ok": False, "id": pack_id, "repo": repo, "tag": tag, "starts": False,
                "error": "%s is larger than the room under %d%%. Nothing was kept." % (title, DISK_LIMIT_PCT)}
    got = hashlib.sha256(blob).hexdigest()
    if got != want:                                       # BEFORE anything is unpacked or written
        return {"ok": False, "id": pack_id, "repo": repo, "tag": tag, "starts": False,
                "error": "%s %s does not match the checksum this kit pins. Nothing was kept." % (title, tag)}
    stage = proot / (".incoming-" + tag.replace("/", "-"))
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
    record = {"ok": True, "id": pack_id, "repo": repo, "tag": tag, "kind": "asset", "sha256": got, "starts": False,
              "dir": "packs/%s/%s" % (pack_id, tag), "at": time.strftime("%Y-%m-%dT%H:%M:%S")}
    extra = {}
    if spec["kind"] == "tools":
        try:
            other = str(json.loads((home / "tools.d" / INSTALLED).read_text(encoding="utf-8")).get("pack") or pack_id)
        except (OSError, ValueError, AttributeError):
            other = pack_id
        if other != pack_id:                              # one tools pack at a time: a second would drop the first's manifests
            return {"ok": False, "id": pack_id, "repo": repo, "tag": tag, "starts": False,
                    "error": "%s: the tools pack %s is already installed here; remove it before this one." % (title, other)}
        got_m = install_manifests(final, home, tag, got, pack_id)
        if got_m.get("error"):
            return {"ok": False, "id": pack_id, "repo": repo, "tag": tag, "starts": False,
                    "error": "%s %s: %s." % (title, tag, got_m["error"])}
        sk = got_m["skipped"]
        extra = {"manifests": got_m["ids"], "skipped": sk}
        line = "%s %s is in this install (sha256 checked). %d tool manifest%s in place%s; nothing was started." % (
            title, tag, len(got_m["ids"]), " is" if len(got_m["ids"]) == 1 else "s are",
            ", %d skipped (%s)" % (len(sk), ", ".join(x["id"] for x in sk)) if sk else "")
    else:
        cmd = _installer(final)
        extra = {"command": cmd}
        line = "%s %s is downloaded and its sha256 matches. Nothing was started or installed.%s" % (
            title, tag, (" To install it, run: " + cmd) if cmd else " It holds no install command.")
    record.update(extra)
    proot.mkdir(parents=True, exist_ok=True)
    rec_path.write_text(json.dumps(record, indent=1) + "\n", encoding="utf-8")
    return dict(record, created=True, record="packs/%s/install.json" % pack_id, line=line)
