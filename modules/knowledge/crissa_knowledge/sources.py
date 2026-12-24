"""The sources, each a name, a refresh period and a collect(): what the index is built from.

  kit      the install's own files                                 every hour, and at once when the version changes
  release  our READMEs and docs from the public repos at a tag     daily (one GET of the tags; the files on a new tag)
  camera   the camera's vendor pages and this camera's own report  monthly (and at Setup)
  files    the User's approved folders                             on the schedule they chose (scan.json every_days)
  memory   what she keeps: memories, documents, day summaries      every ten minutes
  krew     an add-on's manifest (krew's): its folders, its services list; its own index is read live (krew_indexes)

Settings: modules/knowledge/config/knowledge-sources.json, then <state home>/knowledge/sources.json over it (the same
keys). A source's failure is a note in the state, never an exception out of here.
"""
from __future__ import annotations

import json
import os
import re
import sys
import time
from pathlib import Path

from . import fetch, paths, scan

NAMES = ("kit", "release", "camera", "files", "memory", "krew", "manual")
LABELS = {"kit": "this install's own files", "release": "our READMEs and docs at the release tag",
          "camera": "the camera's documentation and firmware notes", "files": "your files (the folders you approved)",
          "memory": "what she keeps (memories, documents, days)", "krew": "krew (its docs and services)",
          "manual": "the manual (tools, skills and workspace)"}
EVERY_S = {"kit": 3600.0, "release": 86400.0, "camera": 30 * 86400.0, "files": None, "memory": 600.0, "krew": 600.0, "manual": 600.0}
KIT_TEXT = (".md", ".txt")
KIT_CONFIG_MAX = 200 * 1024
FOLDER_TEXT = (".md", ".mdx", ".txt", ".rst", ".yaml", ".yml", ".json")


def config(home: Path | None = None) -> dict:
    out: dict = {}
    # the release build writes the public repositories' addresses beside the kit (config/knowledge-release.json); the
    # shipped sources file names no owner
    release_file = Path(paths.PACK) / "config" / "knowledge-release.json"
    for p in (paths.CONFIG / "knowledge-sources.json", release_file,
              (Path(home) if home else paths.home()) / "knowledge" / "sources.json"):
        try:
            d = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if p == release_file and isinstance(d, dict) and "repos" in d and "release" not in d:
            d = {"release": {"repos": d["repos"]}}
        if isinstance(d, dict):
            for k, v in d.items():
                if str(k).startswith("_"):
                    continue
                if isinstance(v, dict) and isinstance(out.get(k), dict):
                    out[k] = dict(out[k], **v)
                else:
                    out[k] = v
    return out


def installed_version(pack: Path | None = None) -> str:
    """The kit's version: a VERSION file, else the install line of its README ("crissa-1.0.6-linux-x86_64"), else ''."""
    pack = Path(pack or paths.PACK)
    try:
        v = (pack / "VERSION").read_text(encoding="utf-8").strip().split()[0]
        if re.match(r"^v?\d+\.\d+\.\d+", v):
            return v.lstrip("v")
    except (OSError, IndexError):
        pass
    try:
        m = re.search(r"crissa-(\d+\.\d+\.\d+)-", (pack / "README.md").read_text(encoding="utf-8", errors="replace"))
        return m.group(1) if m else ""
    except OSError:
        return ""


def _doc(p: Path, title: str, ref: str | None = None) -> dict | None:
    try:
        st = p.stat()
        if st.st_size == 0:
            return None
        return {"ref": ref or str(p), "title": title, "mtime": st.st_mtime,
                "text": p.read_text(encoding="utf-8", errors="replace")}
    except OSError:
        return None


# ---- kit --------------------------------------------------------------------------------------------------------------
def collect_kit(ctx: dict, stats: dict):
    pack = Path(ctx.get("pack") or paths.PACK)
    files: list[Path] = []
    for name in ("README.md", "CREDITS.md", "THIRD-PARTY-NOTICES.md", "MEDIA-LICENSE.md", "CHANGELOG.md", "VERSION"):
        if (pack / name).is_file():
            files.append(pack / name)
    for sub in ("docs", "modules"):
        d = pack / sub
        if d.is_dir():
            files += [p for p in sorted(d.rglob("*")) if p.is_file() and p.suffix.lower() in KIT_TEXT
                      and "/tests/" not in str(p) and "/node_modules/" not in str(p) and "/museum/" not in str(p)]
    cfg = pack / "config"
    if cfg.is_dir():
        files += [p for p in sorted(cfg.glob("*.json")) if p.is_file() and p.stat().st_size <= KIT_CONFIG_MAX
                  and not scan.secret_name(str(p))]
    for p in files:
        rel = p.relative_to(pack).as_posix()
        d = _doc(p, rel)
        if d:
            yield d


# ---- release ----------------------------------------------------------------------------------------------------------
def pick_tag(tags: list[str], version: str) -> str:
    """The installed version's tag when it exists, else the newest (the API's first)."""
    if version:
        for t in tags:
            if t.lstrip("vV") == version.lstrip("vV"):
                return t
    return tags[0] if tags else ""


def collect_release(ctx: dict, stats: dict):
    cfg = (ctx.get("cfg") or {}).get("release") or {}
    repos = cfg.get("repos") or {}
    version = installed_version(ctx.get("pack"))
    cache = Path(ctx.get("cache") or paths.cache_dir()) / "release"
    notes = ctx.setdefault("notes", {})
    if not repos:
        # 12-03: an empty list read nothing and reported ok, so the panel never showed that the release's docs are not
        # followed. It is a warning now (the build writes the list; CRISSA_KNOWLEDGE_REPOS names them by hand).
        empty(ctx, "release", "no repositories are named, so the release's documentation is not read "
                              "(config/knowledge-release.json, or CRISSA_KNOWLEDGE_REPOS)")
    for name, url in repos.items():
        try:
            tags = fetch.github_tags(str(url), "the release tags of %s" % name)
        except Exception as e:  # noqa: BLE001  one repo's failure is its note
            notes[name] = "tags: %s" % e
            tags = []
        tag = pick_tag(tags, version) if tags else ""
        dest = cache / str(name)
        marker = dest / ".tag"
        have = marker.read_text(encoding="utf-8").strip() if marker.is_file() else ""
        if tag and tag != have:
            try:
                what = "the files of %s at %s" % (name, tag)
                done = False
                # 12-04: only the documents of a tag (a repo that carries libraries is past the tarball cap);
                # CRISSA_KNOWLEDGE_RELEASE_DOCS_ONLY=0 is the old whole-tarball read
                if str(os.environ.get("CRISSA_KNOWLEDGE_RELEASE_DOCS_ONLY", "1")).strip() != "0":
                    try:
                        fetch.write_files(fetch.github_docs(str(url), tag, what), dest / "files")
                        done = True
                    except fetch.Refused as e:
                        notes[name] = "documents: %s; trying the tarball" % e
                if not done:
                    raw = fetch.github_tarball(str(url), tag, what)
                    fetch.extract_text(raw, dest / "files")
                marker.write_text(tag + "\n", encoding="utf-8")
                have = tag
                notes[name] = "tag %s fetched" % tag
            except Exception as e:  # noqa: BLE001
                notes[name] = "files at %s: %s" % (tag, e)
        elif tag:
            notes[name] = "tag %s (kept)" % tag
        if tags and tag and tags[0] != tag:
            notes[name] += "; newer tag %s exists" % tags[0]
        froot = dest / "files"
        if have and froot.is_dir():
            for p in sorted(froot.rglob("*")):
                if p.is_file():
                    d = _doc(p, "%s %s: %s" % (name, have, p.relative_to(froot).as_posix()))
                    if d:
                        yield d


# ---- camera -----------------------------------------------------------------------------------------------------------
def _camera_pick():
    mod = Path(ctx_pack()) / "modules" / "presence"
    if not (mod / "crissa_presence" / "camera_pick.py").is_file():
        return None
    if str(mod) not in sys.path:
        sys.path.insert(0, str(mod))
    try:
        from crissa_presence import camera_pick  # noqa: E402
        return camera_pick
    except Exception:  # noqa: BLE001
        return None


_CTX: dict = {}


def ctx_pack() -> Path:
    return Path(_CTX.get("pack") or paths.PACK)


def camera_here(ctx: dict) -> dict:
    """What this install knows about its camera: Setup's choice (camera_pick) and the devices seen now."""
    _CTX.update(ctx)
    out: dict = {"name": str(os.environ.get("CRISSA_KNOWLEDGE_CAMERA") or "").strip(), "choice": {}, "cams": []}
    if str(os.environ.get("CRISSA_NO_CAMERA") or "").strip() == "1":
        out["off"] = True
        return out
    cp = _camera_pick()
    if cp is None:
        return out
    try:
        out["choice"] = cp.read_choice(Path(ctx.get("home") or paths.home()))
    except Exception:  # noqa: BLE001
        pass
    try:
        cams = cp.scan() if sys.platform.startswith("linux") else cp._scan_mac()
        out["cams"] = [{k: c.get(k) for k in ("name", "node", "nodes", "by_id", "pan", "ptz", "vendor", "product")
                        if k in c} for c in (cams or []) if isinstance(c, dict)]
    except Exception:  # noqa: BLE001
        pass
    out["name"] = out["name"] or str(out["choice"].get("name") or (out["cams"][0].get("name") if out["cams"] else "") or "")
    return out


def camera_entries(cfg: dict, name: str) -> list[dict]:
    rows = (cfg.get("camera") or {}).get("cameras") or []
    return [r for r in rows if isinstance(r, dict) and r.get("match") and re.search(str(r["match"]), name or "", re.I)]


def camera_report(ctx: dict, here: dict) -> str:
    lines = ["# This camera", ""]
    if here.get("off"):
        lines.append("This install runs without a camera (--no-camera).")
        return "\n".join(lines)
    ch = here.get("choice") or {}
    lines.append("Setup's choice: %s" % (json.dumps(ch, sort_keys=True) if ch else "none recorded (the first camera found is used)"))
    for c in here.get("cams") or []:
        lines.append("- camera %s" % json.dumps(c, sort_keys=True))
    cp = _camera_pick()
    node = str(ch.get("node") or (here["cams"][0].get("node") if here.get("cams") else "") or "")
    if cp is not None and node and sys.platform.startswith("linux"):
        try:
            lines += ["", "## Controls (what the kernel offers on %s)" % node, "```", json.dumps(cp.controls(node), indent=1), "```"]
        except Exception as e:  # noqa: BLE001
            lines.append("controls: unreadable (%s)" % type(e).__name__)
        try:
            lines += ["", "## Formats", "```", json.dumps(cp.formats(node), indent=1), "```"]
        except Exception as e:  # noqa: BLE001
            lines.append("formats: unreadable (%s)" % type(e).__name__)
    url = str(os.environ.get("CRISSA_CAMERA_URL") or os.environ.get("RAIL_CAMERA_URL") or "").strip()
    if url:
        try:
            raw = fetch.get(url.rstrip("/") + "/v1/firmware", "the camera's firmware status", timeout=4.0)
            lines += ["", "## Firmware status (the grabber's /v1/firmware)", "```", raw.decode("utf-8", "replace")[:4000], "```"]
        except Exception as e:  # noqa: BLE001
            lines += ["", "Firmware status: the grabber did not answer (%s)." % type(e).__name__]
    return "\n".join(lines)


def collect_camera(ctx: dict, stats: dict):
    cfg = ctx.get("cfg") or {}
    cache = Path(ctx.get("cache") or paths.cache_dir()) / "camera"
    notes = ctx.setdefault("notes", {})
    here = camera_here(ctx)
    yield {"ref": "camera:this-camera", "title": "This camera (%s)" % (here.get("name") or "none found"),
           "mtime": time.time(), "text": camera_report(ctx, here)}
    if here.get("off"):
        notes["camera"] = "off (--no-camera): vendor pages not fetched"
        return
    entries = camera_entries(cfg, here.get("name") or "")
    if not entries:
        notes["camera"] = "no vendor pages listed for %r" % (here.get("name") or "no camera")
        return
    for e in entries:
        slug = re.sub(r"[^a-z0-9]+", "-", str(e.get("model") or e.get("match")).lower()).strip("-")
        d = cache / slug
        d.mkdir(parents=True, exist_ok=True)
        got, failed = 0, 0
        for i, url in enumerate(e.get("pages") or []):
            f = d / ("%02d.json" % i)
            fresh = f.is_file() and (time.time() - f.stat().st_mtime) < float(EVERY_S["camera"]) and not ctx.get("force")
            if not fresh:
                try:
                    pg = fetch.page(str(url), "the camera vendor's documentation")
                    if len(pg["text"]) < 200:
                        raise fetch.Refused("%s: no readable text (a page drawn by script)" % url)
                    f.write_text(json.dumps(pg), encoding="utf-8")
                except Exception as ex:  # noqa: BLE001  one page's failure is counted and noted
                    failed += 1
                    notes.setdefault("camera_pages", []).append(str(ex)[:200])
            if f.is_file():
                try:
                    pg = json.loads(f.read_text(encoding="utf-8"))
                    got += 1
                    yield {"ref": pg["ref"], "title": "%s: %s" % (e.get("model") or slug, pg.get("title") or url),
                           "mtime": f.stat().st_mtime, "text": pg["text"]}
                except (OSError, ValueError):
                    continue
        for n in (e.get("notes") or []):
            yield {"ref": "camera:note:%s:%s" % (slug, re.sub(r"\W+", "-", str(n.get("title") or ""))[:40]),
                   "title": "%s: %s" % (e.get("model") or slug, n.get("title") or "note"), "mtime": time.time(),
                   "text": str(n.get("text") or "")}
        notes["camera"] = "%s: %d page(s) indexed%s" % (e.get("model") or slug, got,
                                                         (", %d not fetched" % failed) if failed else "")


# ---- files ------------------------------------------------------------------------------------------------------------
def collect_files(ctx: dict, stats: dict):
    ap = scan.approval(ctx.get("home"))
    notes = ctx.setdefault("notes", {})
    if not ap.get("approved"):
        notes["files"] = "not approved: nothing of your files is read (Setup's Your files, or scan --approve)"
        return
    st: dict = {}
    folders = [str(x) for x in (ap.get("folders") or [])]
    gone = [f for f in folders if not Path(os.path.expanduser(f)).is_dir()]
    if not folders:
        empty(ctx, "files", "approved, but no folder is named, so none of your files is read (Setup's Your files)")
    elif gone:
        # 12-03: his scan.json named a deleted test folder for days and the source said ok with 0 files
        empty(ctx, "files", "%d of %d approved folder%s do%s not exist (%s), so %s not read" % (
            len(gone), len(folders), "" if len(folders) == 1 else "s", "es" if len(gone) == 1 else "",
            ", ".join(gone[:3]), "it is" if len(gone) == 1 else "they are"))
    for d in scan.iter_docs(folders, st):
        yield d
    stats.update({"scan_" + k: v for k, v in st.items()})
    notes["files"] = "%d file(s) in %d folder(s); skipped: %d hidden, %d secret-looking, %d other kinds, %d too big" % (
        st.get("files", 0), st.get("folders", 0), st.get("skipped_hidden", 0), st.get("skipped_secret", 0),
        st.get("skipped_kind", 0), st.get("skipped_big", 0))
    try:
        p = (Path(ctx["home"]) / "knowledge" / "scan.json") if ctx.get("home") else paths.scan_path()
        ap["last_scan"] = time.strftime("%Y-%m-%dT%H:%M:%S")
        p.write_text(json.dumps(ap, indent=1) + "\n", encoding="utf-8")
    except OSError:
        pass


def empty(ctx: dict, name: str, why: str) -> None:
    """A source that read nothing where it should read something: a warning on the panel, not ok (12-03). The refresh
    keeps it as the source's `empty` and the status tile's level is warn while any source has one."""
    ctx.setdefault("empty", {})[name] = why


# ---- memory -----------------------------------------------------------------------------------------------------------
def memory_dir(home: Path | None = None) -> Path:
    return (Path(home) if home else paths.home()) / "memory"


def _memories_text(p: Path) -> str:
    lines = []
    for ln in p.read_text(encoding="utf-8", errors="replace").splitlines():
        try:
            r = json.loads(ln)
        except ValueError:
            continue
        lines.append("%s: %s" % (str(r.get("day") or ""), str(r.get("note") or "")))
    return "\n".join(lines)


def _day_text(p: Path) -> str:
    try:
        d = json.loads(p.read_text(encoding="utf-8", errors="replace"))
    except ValueError:
        return ""
    if not isinstance(d, dict):
        return ""
    out = ["# %s" % (d.get("day") or p.stem)]
    # 12-03: her day files are written by own_tools as {day, asked, shown, remembered}; this reader looked for asks /
    # kept only, so 16 of his 25 day files gave no text but the date. Both spellings are read.
    for k in ("asked", "asks", "shown", "remembered", "kept", "said", "notes"):
        v = d.get(k)
        if isinstance(v, list) and v:
            out.append("%s: %s" % (k, "; ".join(str(x) for x in v[:40])))
        elif isinstance(v, str) and v:
            out.append("%s: %s" % (k, v))
    return "\n".join(out)


def collect_memory(ctx: dict, stats: dict):
    mem = memory_dir(ctx.get("home"))
    f = mem / "memories.jsonl"
    if f.is_file():
        try:
            yield {"ref": str(f), "title": "her memories", "mtime": f.stat().st_mtime, "text": _memories_text(f)}
        except OSError:
            pass
    for p in sorted((mem / "docs").glob("*")) if (mem / "docs").is_dir() else []:
        if p.is_file() and p.stat().st_size <= 2 * 1024 * 1024:
            d = _doc(p, "document: " + p.stem)
            if d:
                yield d
    for p in sorted((mem / "days").glob("*.json")) if (mem / "days").is_dir() else []:
        try:
            yield {"ref": str(p), "title": "day " + p.stem, "mtime": p.stat().st_mtime, "text": _day_text(p)}
        except OSError:
            continue


# ---- krew (an add-on's manifest) ---------------------------------------------------------------------------------------
def friends(home: Path | None = None) -> list[dict]:
    """<state home>/knowledge.d/*.json: {"id", "title", "folders": {name: path}, "index_db": path, "model": "<repo>"}.
    An add-on (krew) names what of its own the index may read, and an index of its own to read live."""
    d = paths.friends_dir() if home is None else Path(home) / "knowledge.d"
    out = []
    for p in sorted(d.glob("*.json")) if d.is_dir() else []:
        try:
            m = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if isinstance(m, dict) and re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,39}", str(m.get("id") or p.stem)):
            m.setdefault("id", p.stem)
            out.append(m)
    return out


def reference_marks(home: Path | None = None) -> dict:
    """Build 29 part K. A manifest may name some of its folders a REFERENCE LIBRARY (third-party documentation about a tool,
    not about her): {"reference": ["tool-docs"]} beside "folders" (names of folders), and "reference_index": true when its
    own index_db is such a library. -> {"prefixes": [the title start of every page of those folders], "labels": [index
    labels]}; old manifests have neither key and give nothing."""
    prefixes, labels = [], []
    for m in friends(home):
        names = m.get("reference")
        if isinstance(names, list):
            for name in names:
                if str(name) in (m.get("folders") or {}):
                    prefixes.append("%s %s: " % (m["id"], name))
        if m.get("reference_index") is True and m.get("index_db"):
            labels.append(str(m["id"]))
    return {"prefixes": prefixes, "labels": labels}


def krew_indexes(home: Path | None = None, env=None, lock_repo: str = "") -> list[tuple[str, str, bool]]:
    """[(label, db path, vectors_ok)]: every friend's index_db that exists, and krew's default place
    ($KREW_HOME/docs-index/index.db) when no manifest names one. vectors_ok when that index's meta says it was built with
    our model (lock_repo), else BM25 only on it."""
    from . import index as ix
    e = os.environ if env is None else env
    out: list[tuple[str, str, bool]] = []
    seen: set[str] = set()
    cands: list[tuple[str, str, str]] = []
    for m in friends(home):
        if m.get("index_db"):
            cands.append((str(m["id"]), os.path.expanduser(str(m["index_db"])), str(m.get("model") or "")))
    kh = Path(os.path.expanduser(str(e.get("KREW_HOME") or "~/.krew")))
    cands.append(("krew", str(kh / "docs-index" / "index.db"), ""))
    for label, p, model in cands:
        if p in seen or not Path(p).is_file():
            continue
        seen.add(p)
        meta_model = str(ix.meta_of(Path(p)).get("model") or model or "")
        out.append((label, p, bool(lock_repo) and lock_repo in meta_model))
    return out


def collect_krew(ctx: dict, stats: dict):
    home = Path(ctx.get("home") or paths.home())
    notes = ctx.setdefault("notes", {})
    n_files, n_friends = 0, 0
    for m in friends(home):
        n_friends += 1
        for name, folder in (m.get("folders") or {}).items():
            root = Path(os.path.expanduser(str(folder)))
            if not root.is_dir():
                continue
            for p in sorted(root.rglob("*")):
                if p.is_file() and p.suffix.lower() in FOLDER_TEXT and not scan.secret_name(str(p)) \
                        and not scan.hidden(p, root) and p.stat().st_size <= 2 * 1024 * 1024:
                    d = _doc(p, "%s %s: %s" % (m["id"], name, p.relative_to(root).as_posix()))
                    if d:
                        n_files += 1
                        yield d
    pd = home / "panel.d"
    for p in sorted(pd.glob("*.json")) if pd.is_dir() else []:
        try:
            man = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if not isinstance(man, dict) or not man.get("tiles"):
            continue
        aid = str(man.get("id") or p.stem)
        lines = ["# %s services" % (man.get("title") or aid), "", "The add-on %s registers these on the Control Panel:" % aid, ""]
        for t in man.get("tiles") or []:
            if isinstance(t, dict):
                lines.append("- %s%s%s" % (t.get("label") or t.get("unit") or t.get("match") or "?",
                                           (" (unit %s)" % t["unit"]) if t.get("unit") else "",
                                           (" on port %s" % t["port"]) if t.get("port") else ""))
        yield {"ref": "addon:%s:services" % aid, "title": "%s services" % aid, "mtime": p.stat().st_mtime,
               "text": "\n".join(lines)}
    idx = krew_indexes(home)
    notes["krew"] = ("%d manifest(s), %d file(s); %s" % (n_friends, n_files, (
        "index read live: " + ", ".join(l for l, _p, _v in idx)) if idx else "no index of its own found")) \
        if (n_friends or idx) else "not installed: the agent framework's docs come with krew"


# ---- manual (build 30: tool manifests, skills, her workspace) ------------------------------------------------------------
def collect_manual(ctx: dict, stats: dict):
    """Three pages under <home>/memory/manual/ made from the tool manifests, the skills (the kit's and her own) and the
    Library / Projects / Intake (lib/crissa_manual.py). Rewritten only when their words change; read as ordinary files."""
    from . import _shared  # noqa: PLC0415
    man = _shared.shared("crissa_manual")
    home = Path(ctx.get("home") or paths.home())
    if not man.on():
        empty(ctx, "manual", "the manual is off here (CRISSA_MANUAL=0)")
        return
    man.write_pages(home, ctx.get("pack") or paths.PACK)
    for p in man.sources(home):
        d = _doc(p, "manual: " + p.stem)
        if d:
            yield d


COLLECT = {"kit": collect_kit, "release": collect_release, "camera": collect_camera, "files": collect_files,
           "memory": collect_memory, "krew": collect_krew, "manual": collect_manual}


def every_s(name: str, home: Path | None = None) -> float | None:
    if name == "files":
        ap = scan.approval(home)
        if not ap.get("approved"):
            return None
        return max(1.0, float(ap.get("every_days") or scan.DEFAULT_EVERY_DAYS)) * 86400.0
    return EVERY_S.get(name)
