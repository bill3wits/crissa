"""What the module fetches from the web, and nothing else: the public repos' tags and files at a tag, the camera
vendor's public pages, and (embed.py) the model files at install. Every call goes through the egress switch
(lib/crissa_egress.urlopen: refused while kill-search is on). Sizes are capped; a tarball is unpacked by hand so no
member may write outside its folder; nothing here runs anything it fetched.
"""
from __future__ import annotations

import io
import json
import re
import tarfile
from html.parser import HTMLParser
from pathlib import Path

from ._shared import shared

UA = "Crissa-knowledge/1 (+local index of public documentation; one request per page)"
MAX_PAGE = 4 * 1024 * 1024
MAX_TAR = 200 * 1024 * 1024
MAX_MEMBER = 2 * 1024 * 1024
TEXT_EXT = (".md", ".mdx", ".txt", ".rst", ".json", ".yaml", ".yml")
SKIP_PARTS = ("tests/", "test/", "node_modules/", ".git/", "__pycache__/", "venv/", ".venv/")


class Refused(Exception):
    """A fetch the switch, a size cap or the server refused: said, never raised past the source."""


def get(url: str, what: str, *, timeout: float = 30.0, max_bytes: int = MAX_PAGE, headers: dict | None = None) -> bytes:
    import urllib.request
    E = shared("crissa_egress")
    try:
        E.check(url, what)
    except OSError as e:                      # kill-search is on: said to the source, never raised past it
        raise Refused(str(e)) from None
    ok, why = E.may_reach(url, what)          # b30: offline mode is on = refused (a press still reads: no `repeating` here)
    if not ok:
        raise Refused(why)
    req = urllib.request.Request(url, headers=dict({"User-Agent": UA, "Accept": "*/*"}, **(headers or {})))
    try:
        with E.urlopen(req, timeout, what) as r:
            out = bytearray()
            while True:
                b = r.read(1 << 16)
                if not b:
                    break
                out += b
                if len(out) > max_bytes:
                    raise Refused("%s: larger than %d bytes" % (url, max_bytes))
            return bytes(out)
    except Refused:
        raise
    except Exception as e:  # noqa: BLE001
        raise Refused("%s: %s: %s" % (what, type(e).__name__, str(e)[:160])) from None


def github_repo(url: str) -> tuple[str, str] | None:
    m = re.match(r"^https?://github\.com/([A-Za-z0-9_.-]+)/([A-Za-z0-9_.-]+?)(?:\.git)?/?$", str(url or "").strip())
    return (m.group(1), m.group(2)) if m else None


def github_tags(repo_url: str, what: str = "the release tags") -> list[str]:
    """The repo's tag names, newest first (the API's order). One request."""
    o = github_repo(repo_url)
    if not o:
        raise Refused("%s is not a github repository address" % repo_url)
    raw = get("https://api.github.com/repos/%s/%s/tags?per_page=50" % o, what, timeout=20.0,
              headers={"Accept": "application/vnd.github+json"})
    try:
        rows = json.loads(raw.decode("utf-8", "replace"))
    except ValueError:
        raise Refused("the tags answer is not JSON") from None
    return [str(r.get("name")) for r in rows if isinstance(r, dict) and r.get("name")]


def github_tarball(repo_url: str, tag: str, what: str = "the release files") -> bytes:
    o = github_repo(repo_url)
    if not o:
        raise Refused("%s is not a github repository address" % repo_url)
    return get("https://codeload.github.com/%s/%s/tar.gz/refs/tags/%s" % (o[0], o[1], tag), what, timeout=120.0,
               max_bytes=MAX_TAR)


MAX_DOC_FILES = 400
MAX_DOCS_TOTAL = 20 * 1024 * 1024


def doc_path(rel: str) -> bool:
    """The documents of a tag: README*, CHANGELOG* at the top, and text under docs/."""
    parts = Path(rel).parts
    if not parts or any(p in ("..", "") for p in parts) or Path(rel).is_absolute():
        return False
    if len(parts) == 1:
        low = parts[0].lower()
        return low.startswith(("readme", "changelog")) and low.endswith(TEXT_EXT)
    return parts[0] == "docs" and rel.lower().endswith(TEXT_EXT) and not any(k in rel + "/" for k in SKIP_PARTS)


def github_docs(repo_url: str, tag: str, what: str = "the release documents") -> dict[str, bytes]:
    """Only the documents of a tag (doc_path) plus the release notes, never the whole tarball (a repo that carries
    libraries is far past MAX_TAR): the tag's tree by the API, then each matching blob from raw.githubusercontent.com.
    Per-file, count and total caps. Raises Refused when the tree cannot be listed."""
    import urllib.parse
    o = github_repo(repo_url)
    if not o:
        raise Refused("%s is not a github repository address" % repo_url)
    q = urllib.parse.quote(tag, safe="")
    raw = get("https://api.github.com/repos/%s/%s/git/trees/%s?recursive=1" % (o[0], o[1], q), what, timeout=30.0,
              max_bytes=MAX_PAGE * 4, headers={"Accept": "application/vnd.github+json"})
    try:
        tree = json.loads(raw.decode("utf-8", "replace"))
    except ValueError:
        raise Refused("the tree answer is not JSON") from None
    if not isinstance(tree, dict) or not isinstance(tree.get("tree"), list):
        raise Refused("the tree answer has no tree")
    out: dict[str, bytes] = {}
    total = 0
    for e in tree["tree"]:
        if not isinstance(e, dict) or e.get("type") != "blob":
            continue
        rel = str(e.get("path") or "")
        size = int(e.get("size") or 0)
        if not doc_path(rel) or size <= 0 or size > MAX_MEMBER:
            continue
        if len(out) >= MAX_DOC_FILES or total + size > MAX_DOCS_TOTAL:
            break
        try:
            data = get("https://raw.githubusercontent.com/%s/%s/%s/%s" % (o[0], o[1], q, urllib.parse.quote(rel)),
                       what, timeout=30.0, max_bytes=MAX_MEMBER)
        except Refused:
            continue
        total += len(data)
        out[rel] = data
    try:
        rel_raw = get("https://api.github.com/repos/%s/%s/releases/tags/%s" % (o[0], o[1], q), what, timeout=20.0,
                      headers={"Accept": "application/vnd.github+json"})
        body = str((json.loads(rel_raw.decode("utf-8", "replace")) or {}).get("body") or "").strip()
        if body:
            out["RELEASE-NOTES.md"] = ("# Release notes %s\n\n%s\n" % (tag, body)).encode("utf-8")[:MAX_MEMBER]
    except (Refused, ValueError, AttributeError):
        pass
    if not out:
        raise Refused("no documents found at %s" % tag)
    return out


def write_files(files: dict[str, bytes], dest: Path) -> list[Path]:
    """Empty dest, then write the given relative paths under it (inside dest only)."""
    dest = Path(dest)
    if dest.exists():
        for p in sorted(dest.rglob("*"), reverse=True):
            if p.is_file() or p.is_symlink():
                p.unlink()
            elif p.is_dir():
                p.rmdir()
    dest.mkdir(parents=True, exist_ok=True)
    out = []
    for rel, data in files.items():
        t = (dest / rel).resolve()
        if dest.resolve() not in t.parents:
            continue
        t.parent.mkdir(parents=True, exist_ok=True)
        t.write_bytes(data)
        out.append(t)
    return out


def safe_member(m: tarfile.TarInfo) -> bool:
    if not m.isfile() or m.size > MAX_MEMBER or m.size == 0:
        return False
    parts = Path(m.name).parts
    if not parts or any(p in ("..", "") for p in parts) or Path(m.name).is_absolute():
        return False
    return True


def extract_text(tar_bytes: bytes, dest: Path, *, exts=TEXT_EXT, skip_parts=SKIP_PARTS, strip_top: bool = True,
                 max_total: int = 50 * 1024 * 1024) -> list[Path]:
    """Write the archive's text files under dest (the top folder dropped), regular files only, inside dest only.
    Returns the paths written; dest is emptied first so a file gone from the tag is gone here."""
    dest = Path(dest)
    if dest.exists():
        for p in sorted(dest.rglob("*"), reverse=True):
            if p.is_file() or p.is_symlink():
                p.unlink()
            elif p.is_dir():
                p.rmdir()
    dest.mkdir(parents=True, exist_ok=True)
    out: list[Path] = []
    total = 0
    with tarfile.open(fileobj=io.BytesIO(tar_bytes), mode="r:gz") as tf:
        for m in tf:
            if not safe_member(m):
                continue
            rel = Path(*Path(m.name).parts[1:]) if strip_top and len(Path(m.name).parts) > 1 else Path(m.name)
            s = rel.as_posix()
            if not s.lower().endswith(tuple(exts)) or any(k in s for k in skip_parts):
                continue
            target = (dest / rel).resolve()
            if dest.resolve() not in target.parents:
                continue
            f = tf.extractfile(m)
            if f is None:
                continue
            data = f.read()
            total += len(data)
            if total > max_total:
                break
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)
            out.append(target)
    return out


class _Text(HTMLParser):
    SKIP = {"script", "style", "noscript", "svg", "nav", "footer", "header"}

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.title, self.parts, self.skip, self.in_title = "", [], 0, False

    def handle_starttag(self, tag, attrs):
        if tag in self.SKIP:
            self.skip += 1
        if tag == "title":
            self.in_title = True
        if tag in ("p", "div", "br", "li", "tr", "h1", "h2", "h3", "h4", "section", "article"):
            self.parts.append("\n")
        if tag in ("h1", "h2", "h3", "h4"):
            self.parts.append("#" * int(tag[1]) + " ")

    def handle_endtag(self, tag):
        if tag in self.SKIP and self.skip:
            self.skip -= 1
        if tag == "title":
            self.in_title = False
        if tag in ("h1", "h2", "h3", "h4", "p", "li"):
            self.parts.append("\n")

    def handle_data(self, data):
        if self.in_title:
            self.title += data
        elif not self.skip:
            self.parts.append(data)


def html_text(raw: bytes | str) -> tuple[str, str]:
    """(title, text) of a page: scripts, styles and chrome dropped, headings kept as markdown headings."""
    s = raw.decode("utf-8", "replace") if isinstance(raw, (bytes, bytearray)) else str(raw)
    p = _Text()
    try:
        p.feed(s)
    except Exception:  # noqa: BLE001  a broken page is still text
        pass
    text = re.sub(r"[ \t]+", " ", "".join(p.parts))
    text = re.sub(r"\n{3,}", "\n\n", text).strip()
    return " ".join(p.title.split())[:200], text


def page(url: str, what: str) -> dict:
    """One public page as a document: {"ref": url, "title", "text"}."""
    raw = get(url, what)
    title, text = html_text(raw)
    return {"ref": url, "title": title or url, "text": text}
